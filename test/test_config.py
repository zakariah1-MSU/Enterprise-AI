"""Manual smoke test: checks that settings load from .env. Usage: python test/test_config.py"""

from app.config import get_settings

print("Running test_config.py")
print(f"AWS Region: {get_settings().aws_region}")
