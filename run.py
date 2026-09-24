"""Start de KasScan-webapp: python run.py (standaard op http://127.0.0.1:5000)."""

import os

from kasscan import create_app

app = create_app()

if __name__ == "__main__":
    app.run(host=os.environ.get("KASSCAN_HOST", "127.0.0.1"), port=int(os.environ.get("KASSCAN_POORT", "5000")), debug=False)
