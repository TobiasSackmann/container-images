import os

c = get_config()  # noqa: F821 — supplied by Jupyter
token = os.environ.get("JUPYTER_TOKEN", "")
if len(token) < 32:
    raise RuntimeError("JUPYTER_TOKEN must contain at least 32 characters")
c.IdentityProvider.token = token
c.ServerApp.ip = "0.0.0.0"
c.ServerApp.port = 8888
c.ServerApp.open_browser = False
c.ServerApp.allow_remote_access = True
c.ServerApp.trust_xheaders = True
c.ServerApp.root_dir = os.environ.get("JUPYTER_WORK_DIR", "/home/jovyan/work")
c.ServerApp.default_url = "/lab"
c.ServerApp.show_banner = False
c.ServerApp.log_level = "WARN"
# Keep same-origin and XSRF checks enabled. Single trusted user, not a multi-user hub.

c.KernelManager.transport = "ipc"
