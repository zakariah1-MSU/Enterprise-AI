from app.config import Settings, get_settings

print("Running test_config.py")
print(f"AWS Region: {get_settings().aws_region}")