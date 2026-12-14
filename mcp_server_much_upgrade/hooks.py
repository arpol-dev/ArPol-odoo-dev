# Valeurs par défaut durcies, posées une seule fois à l'installation : un paramètre déjà
# présent (réglage fait par un administrateur) n'est jamais écrasé.
HARDENED_DEFAULTS = {
    "mcp_server.enable_oauth": "False",
    "mcp_server.enable_rate_limiting": "True",
}


def post_init_hook(env):
    params = env["ir.config_parameter"].sudo()
    for key, value in HARDENED_DEFAULTS.items():
        if params.get_param(key) is False:
            params.set_param(key, value)
    env.registry.clear_cache()
