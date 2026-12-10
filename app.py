import logging
from flask import Flask

app = Flask(__name__)
logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")

@app.get("/")
def index():
    app.logger.info("GET / served")
    return "Hello from Al's OCI SRE demo!\n", 200

@app.get("/health")
def health():
    return {"status": "ok"}, 200
