"""Create missing local configuration without replacing existing credentials."""
from pathlib import Path
import secrets

root = Path(__file__).resolve().parents[1]
env = root / '.env'
if not env.exists():
    env.write_text((root / '.env.example').read_text())
lines = env.read_text().splitlines()
values = {line.split('=', 1)[0]: line.split('=', 1)[1] for line in lines if '=' in line and not line.startswith('#')}
if not values.get('SECRET_KEY') or values.get('SECRET_KEY', '').startswith('generate-'):
    lines = [line for line in lines if not line.startswith('SECRET_KEY=')]
    lines.append('SECRET_KEY=' + secrets.token_urlsafe(48))
env.write_text('\n'.join(lines) + '\n')
env.chmod(0o600)
print('Local configuration is ready. Existing service credentials were preserved.')
