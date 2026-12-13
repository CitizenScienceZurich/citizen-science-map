"""Institution configuration: one folder per institution (context/<id>/), one entry point (instance.toml).

Code never names an institution, a site or an account: it asks this package.

    SCP_INSTANCE=csz python3 -m instance check          # validates the configuration (no network)
"""
from .config import ConfigError, Instance, load  # noqa: F401
