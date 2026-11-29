"""Start the read-only MCP on the local MertsPlatform Compose network."""

import os
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit, urlunsplit


env_file = Path(__file__).resolve().parents[2] / '.env'
if not env_file.is_file():
    raise SystemExit('MertsPlatform .env is missing.')

values = []
for line in env_file.read_text(encoding='utf-8').splitlines():
    key, sep, value = line.strip().partition('=')
    if sep and key.strip() == 'DATABASE_URL':
        values.append(value.strip().strip('"\''))

if len(values) != 1:
    raise SystemExit('Set one DATABASE_URL in the MertsPlatform .env file.')

try:
    url = urlsplit(values[0])
    if (
        url.scheme not in ('postgresql', 'postgres')
        or url.hostname != 'db'
        or url.port not in (None, 5432)
        or not url.path.strip('/')
        or not url.username
        or ',' in url.netloc.rsplit('@', 1)[-1]
    ):
        raise ValueError
except ValueError:
    raise SystemExit('DATABASE_URL must point to the local Compose service db:5432.') from None

# Keep routing and transaction defaults local even if .env has libpq overrides.
parameters = urlencode({
    'sslmode': 'disable',
    'options': '-c default_transaction_read_only=on -c statement_timeout=15000 -c lock_timeout=2000',
}, quote_via=quote)
env = {key: value for key, value in os.environ.items() if key not in ('DOCKER_CONTEXT', 'DOCKER_HOST')}
env['DATABASE_URI'] = urlunsplit((url.scheme, url.netloc, url.path, parameters, ''))
os.execvpe('docker', [
    'docker', '--host', 'unix:///var/run/docker.sock', 'run', '--init', '--rm', '-i',
    '--pull', 'never', '--network', 'mertsplatform_default', '--env', 'DATABASE_URI',
    'crystaldba/postgres-mcp:latest', '--access-mode=restricted',
], env)
