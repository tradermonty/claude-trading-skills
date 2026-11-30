# Running skills in the sandbox

`Dockerfile.sandbox` builds a least-privilege image for running skill scripts and the
unattended maintenance jobs (see [maintenance-runbook.md](maintenance-runbook.md)). Base
images are pinned by digest and tracked by Dependabot's `docker` ecosystem;
`.dockerignore` keeps `.git`, local env and credential files, logs and caches out of the
image.

## Offline skills

Skills that need no network (position-sizer, data-quality-checker, the calculation-only
skills) run with no network at all:

```bash
docker build -f Dockerfile.sandbox -t trading-skills-sandbox .
mkdir -p work
docker run --rm --read-only --tmpfs /tmp --cap-drop ALL \
  --security-opt no-new-privileges --network none --user "$(id -u):$(id -g)" \
  -v "$PWD/work:/work" trading-skills-sandbox \
  python /app/skills/position-sizer/scripts/position_sizer.py \
    --entry 155.00 --stop 148.50 --account-size 100000 --risk-pct 1.0 --output-dir /work
```

Reports land in `./work`. Inside the container the root filesystem is read-only, only
`/tmp` and `/work` are writable, there are no Linux capabilities, privilege escalation is
blocked, and there is no route out.

## Network skills behind an egress allowlist

Skills that call Financial Modeling Prep or FINVIZ run on a Docker network that has no
route out (`--internal`). The only way out is a forward proxy that allows HTTPS
`CONNECT` to three hosts:

| Host | Used by |
| --- | --- |
| `financialmodelingprep.com` | every FMP skill |
| `elite.finviz.com` | FINVIZ Elite screeners |
| `finviz.com` | public FINVIZ screener (theme-detector `--dynamic-stocks`) |

Everything else is refused: other hosts, look-alike domains, other ports and plain HTTP.
TLS runs end to end through the tunnel, so the proxy sees host names but not API keys or
response data.

1. Save the proxy config as `squid.conf` outside the repository:

   ```
   http_port 3128
   acl allowed dstdomain -n financialmodelingprep.com elite.finviz.com finviz.com
   acl SSL_ports port 443
   acl CONNECT method CONNECT
   http_access deny !CONNECT
   http_access deny !SSL_ports
   http_access allow allowed
   http_access deny all
   cache deny all
   ```

   `dstdomain` entries without a leading dot match the exact host only. `-n` stops Squid
   doing a reverse DNS lookup when a client asks for a raw IP address, so the request is
   refused without a lookup an outside DNS server could see.

2. Start the proxy on the internal network, then give it (and only it) an outside route:

   ```bash
   docker network create --internal skills-egress
   docker run -d --name egress-proxy --network skills-egress \
     -v "$PWD/squid.conf:/etc/squid/squid.conf:ro" \
     ubuntu/squid@sha256:6a097f68bae708cedbabd6188d68c7e2e7a38cedd05a176e1cc0ba29e3bbe029
   docker network connect bridge egress-proxy
   ```

3. Run the skill on the internal network with the proxy set. Pass keys by name so their
   values come from your shell, never from a file or the command line:

   ```bash
   docker run --rm --read-only --tmpfs /tmp --cap-drop ALL \
     --security-opt no-new-privileges --network skills-egress --user "$(id -u):$(id -g)" \
     -e HTTPS_PROXY=http://egress-proxy:3128 -e FMP_API_KEY \
     -v "$PWD/work:/work" trading-skills-sandbox \
     python /app/skills/economic-calendar-fetcher/scripts/get_economic_calendar.py \
       --output /work/economic_calendar.md
   ```

4. Stop it afterwards: `docker rm -f egress-proxy && docker network rm skills-egress`.

`requests` and `urllib` read `HTTPS_PROXY`. A library that ignores it fails to connect
rather than bypassing the proxy, because the skill container has no other route. That
includes yfinance (curl_cffi) and any skill that also needs another host. Add a host to
the `acl allowed` line only after checking it against the skill's `permissions.network`
block in `SKILL.md`.

`raw.githubusercontent.com` is deliberately not allowed. The proxy sees only the host
name, so allowing it would let a skill download anything from any GitHub repository.
Six skills use it:

| Skill | What it fetches | In the sandbox |
| --- | --- | --- |
| vcp-screener, parabolic-short-trade-planner | S&P 500 list (`datasets/s-and-p-500-companies`), only when the FMP key cannot get constituents (free plan, or keys created after 2025-08-31) | Give the symbols yourself: vcp-screener `--universe SYM ...`; parabolic `--universe finviz-csv --universe-csv /work/symbols.csv` (symbol in the first column). Or use an FMP plan that serves `sp500-constituent` |
| uptrend-analyzer, sector-analyst, breadth-chart-analyst, theme-detector | `tradermonty/uptrend-dashboard` CSVs | Run outside the sandbox. theme-detector still runs without them, minus the uptrend data |

### Checking the allowlist without sending traffic

Skip step 2's `docker network connect`, so the proxy itself has no route out, and run:

```bash
docker run --rm --network skills-egress -e HTTPS_PROXY=http://egress-proxy:3128 \
  trading-skills-sandbox python -c "
import re, requests
for url in ('https://financialmodelingprep.com/', 'https://example.com/',
            'https://financialmodelingprep.com:8443/', 'https://1.1.1.1/'):
    try: requests.get(url, timeout=8)
    except Exception as e: print(re.search(r'Tunnel connection failed: (\d+)', repr(e)).group(1), url)
"
```

Allowed hosts print `503` (the proxy tried to connect and had no route); denied ones print
`403`. `docker logs egress-proxy` shows `TCP_TUNNEL` or `TCP_DENIED` for each.

## Limits

- The allowlist works on host names. It does not stop a skill sending data to FMP or
  FINVIZ themselves, for example in a query string.
- DNS: on the `--internal` network Docker's embedded resolver answers container names
  (`egress-proxy`) but does not resolve outside names, and the skill container cannot
  reach an outside DNS server directly (`Network is unreachable`). Checked on Docker
  Engine 29.5 (Docker Desktop); older Docker releases may forward outside lookups on
  internal networks, so re-check there. Do not give the skill container `--dns` pointing
  at a resolver it can reach, and keep DNS servers off the internal network. Only Squid
  resolves outside names, and only for allowed hosts.
- The sandbox limits what a run can reach, not what it can compute. Review skill code as
  usual.
