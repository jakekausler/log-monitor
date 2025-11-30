"""Environment variable resolution for configuration."""

import os
import re
from typing import Any


class ConfigResolverError(Exception):
    """Error during config resolution."""
    pass


# Pattern matches ${VAR} or ${VAR:-default}
ENV_VAR_PATTERN = re.compile(r'\$\{([^}:]+)(?::-([^}]*))?\}')


def resolve_env_vars(config: dict[str, Any], env: dict[str, str] | None = None) -> dict[str, Any]:
    """Resolve environment variable references in config.

    Args:
        config: Configuration dictionary with potential ${VAR} references.
        env: Environment dict to use. Defaults to os.environ.

    Returns:
        New config dict with variables resolved.

    Raises:
        ConfigResolverError: If required variable is not set.
    """
    if env is None:
        env = dict(os.environ)

    return _resolve_value(config, env)


def _resolve_value(value: Any, env: dict[str, str]) -> Any:
    """Recursively resolve environment variables in a value."""
    if isinstance(value, dict):
        return {k: _resolve_value(v, env) for k, v in value.items()}
    elif isinstance(value, list):
        return [_resolve_value(item, env) for item in value]
    elif isinstance(value, str):
        return _resolve_string(value, env)
    else:
        return value


def _resolve_string(value: str, env: dict[str, str]) -> str:
    """Resolve environment variables in a string."""
    def replacer(match: re.Match) -> str:
        var_name = match.group(1)
        default = match.group(2)

        if var_name in env:
            return env[var_name]
        elif default is not None:
            return default
        else:
            raise ConfigResolverError(
                f"Environment variable '{var_name}' is not set and has no default"
            )

    return ENV_VAR_PATTERN.sub(replacer, value)
