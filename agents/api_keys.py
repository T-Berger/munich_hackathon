import json
import os
from typing import Dict, Any

def get_brand_api_key(brand_id: str, key_name: str) -> str:
    """Retrieve an API key for a specific brand from config, falling back to os.getenv."""
    if os.path.exists("config/brands.json"):
        with open("config/brands.json", "r", encoding="utf-8") as f:
            try:
                brands = json.load(f)
                brand = brands.get(brand_id, {})
                env_overrides = brand.get("env_overrides", {})
                val = env_overrides.get(key_name)
                if val:
                    return val
            except json.JSONDecodeError:
                pass
                
    return os.getenv(key_name, "")
