import os
import uvicorn

from app.core.settings import get_settings


if __name__ == "__main__":
    settings = get_settings()
    debug = bool(settings.debug)
    host = str(settings.host)
    port = int(settings.port)
    forwarded_ips = os.environ.get(
        "FORWARDED_ALLOW_IPS",
        "127.0.0.1,172.16.0.0/12,10.0.0.0/8,192.168.0.0/16",
    )
    print(f"Server running at http://{host}:{port}")
    print(f"Hot reload: {'ON' if debug else 'OFF'} (set DEBUG=0 to disable)")
    uvicorn.run(
        "app.main:app",
        host=host,
        port=port,
        reload=debug,
        proxy_headers=True,
        forwarded_allow_ips=forwarded_ips,
    )
