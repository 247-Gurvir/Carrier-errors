
import os
import sqlite3
from flask import Flask, request, jsonify
import requests
import logging

# =============================
# CONFIG
# =============================
SLACK_WEBHOOK = os.getenv("SLACK_WEBHOOK")
DB_FILE = "carrier_history.db"

app = Flask(__name__)
logging.basicConfig(level=logging.INFO)

# =============================
# DATABASE SETUP
# =============================
conn = sqlite3.connect(DB_FILE, check_same_thread=False)
cursor = conn.cursor()

cursor.execute("""
CREATE TABLE IF NOT EXISTS orders (
    order_number TEXT PRIMARY KEY,
    carrier TEXT,
    method TEXT
)
""")
conn.commit()

# =============================
# SLACK FUNCTION
# =============================
def send_slack(message):
    try:
        requests.post(SLACK_WEBHOOK, json={"text": message})
    except Exception as e:
        logging.error(f"Slack error: {e}")

# =============================
# WEBHOOK ENDPOINT
# =============================
@app.route("/shiphero-webhook", methods=["POST"])
def shiphero_webhook():

    data = request.json

    shipment = data.get("data", {}).get("shipment")
    if not shipment:
        return jsonify({"status": "ignored"}), 200

    order_number = shipment.get("order_number")
    new_carrier = shipment.get("shipping_carrier") or "None"
    new_method = shipment.get("shipping_method") or "None"
    in_tote = shipment.get("in_tote")

    # :rotating_light: ONLY ALERT IF ORDER IS IN TOTE
    if not in_tote:
        return jsonify({"status": "not in tote"}), 200

    # Check if label was voided
    voided = shipment.get("voided")

    # Get previous values
    cursor.execute(
        "SELECT carrier, method FROM orders WHERE order_number = ?",
        (order_number,)
    )
    row = cursor.fetchone()

    if row:
        prev_carrier, prev_method = row

        # Carrier/Method changed
        if prev_carrier != new_carrier or prev_method != new_method:
            message = (
                f":rotating_light: Carrier Changed (IN TOTE)\n\n"
                f"Order: {order_number}\n"
                f"Previous: {prev_carrier} / {prev_method}\n"
                f"Updated: {new_carrier} / {new_method}"
            )
            send_slack(message)

        # Label voided
        if voided:
            message = (
                f":warning: Label Voided (IN TOTE)\n\n"
                f"Order: {order_number}\n"
                f"Carrier: {new_carrier}\n"
                f"Method: {new_method}"
            )
            send_slack(message)

        # Update DB
        cursor.execute("""
            UPDATE orders
            SET carrier = ?, method = ?
            WHERE order_number = ?
        """, (new_carrier, new_method, order_number))

    else:
        # First time seeing this order
        cursor.execute("""
            INSERT INTO orders (order_number, carrier, method)
            VALUES (?, ?, ?)
        """, (order_number, new_carrier, new_method))

    conn.commit()

    return jsonify({"status": "processed"}), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
