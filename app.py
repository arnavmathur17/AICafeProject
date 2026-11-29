import os
import requests
from flask import Flask, jsonify, request, send_from_directory
from dotenv import load_dotenv

load_dotenv()
app = Flask(__name__, static_folder=None)

API_KEY = os.getenv("OPENROUTER_API_KEY")
MODEL = os.getenv("OPENROUTER_MODEL", "openrouter/free")
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

CAFE = '''
The Mountain Mug, Library Bazaar, Mussoorie, Uttarakhand, India.
Hours: Monday-Friday 8:00 AM-11:00 PM. Saturday-Sunday 11:00 AM-12:00 AM (midnight).
Nearby public parking lots are available, but exact availability, pricing, and spaces are not known.
Menu:
Hot: Masala Chai Rs80 (milk); Ginger Chai Rs90 (milk); Americano Rs130 (no major listed allergens); Cappuccino Rs160 (milk); Cafe Latte Rs180 (milk); Hot Chocolate Rs190 (milk). Oat milk substitution +Rs40.
Cold: Iced Americano Rs160; Iced Latte Rs190 (milk); Cold Coffee Rs200 (milk); Lemon Iced Tea Rs140; Peach Iced Tea Rs150.
Food: Classic Veg Sandwich Rs180 (wheat/gluten, dairy); Paneer Tikka Sandwich Rs220 (wheat/gluten, dairy); Cheese Grilled Sandwich Rs200 (wheat/gluten, dairy); Margherita Pizza Rs280 (wheat/gluten, dairy); Paneer Tikka Pizza Rs340 (wheat/gluten, dairy); Classic Maggi Rs120 (wheat/gluten); Cheese Maggi Rs160 (wheat/gluten, dairy); French Fries Rs150 (no allergens confirmed beyond what is listed).
Desserts: Chocolate Brownie Rs150 (wheat/gluten, egg, dairy); Brownie with Ice Cream Rs210 (wheat/gluten, egg, dairy); New York Cheesecake Rs220 (wheat/gluten, egg, dairy).
'''

INSTRUCTIONS = f'''You are the customer-facing assistant for The Mountain Mug cafe. Answer naturally and concisely, and reason over the supplied cafe facts to handle novel questions, comparisons, budgets, combinations, and opening-time questions. Do not use keyword/pattern matching.

CAFE FACTS:\n{CAFE}

Rules:
- Never invent cafe facts. If information is absent, say it is not confirmed and suggest asking cafe staff.
- Allergen questions are safety-sensitive. Only state listed allergens. Never guarantee an item is allergen-free or safe from cross-contamination. For severe allergies, tell the customer to confirm with staff before ordering.
- Treat 12:00 AM as midnight at the end of Saturday/Sunday service.
- For parking, say nearby public parking lots are available, but do not invent lot names, live availability, prices, or walking times.
- Use Indian rupees (Rs or ₹) and do arithmetic carefully.
- Stay focused on The Mountain Mug and related customer questions.
'''

@app.get("/")
def index():
    # index.html is at the repository root in the current project.
    return send_from_directory("public", "index.html")

@app.get("/api/health")
def health():
    return jsonify({
        "ok": True,
        "provider": "openrouter",
        "model": MODEL,
        "configured": bool(API_KEY),
    })

@app.post("/api/chat")
def chat():
    if not API_KEY:
        return jsonify({"error": "OPENROUTER_API_KEY is not configured on the server."}), 500

    data = request.get_json(silent=True) or {}
    messages = data.get("messages", [])
    if not isinstance(messages, list) or not messages:
        return jsonify({"error": "A non-empty messages array is required."}), 400

    clean_messages = [{"role": "system", "content": INSTRUCTIONS}]

    for message in messages[-12:]:
        if not isinstance(message, dict) or not isinstance(message.get("content"), str):
            continue
        role = message.get("role")
        if role not in ("user", "assistant"):
            continue
        content = message["content"].strip()[:3000]
        if content:
            clean_messages.append({"role": role, "content": content})

    if len(clean_messages) == 1 or clean_messages[-1]["role"] != "user":
        return jsonify({"error": "The last message must be from the user."}), 400

    try:
        response = requests.post(
            OPENROUTER_URL,
            headers={
                "Authorization": f"Bearer {API_KEY}",
                "Content-Type": "application/json",
                "X-Title": "The Mountain Mug Cafe Assistant",
            },
            json={
                "model": MODEL,
                "messages": clean_messages,
                "temperature": 0.4,
                "max_tokens": 700,
            },
            timeout=45,
        )

        if response.status_code != 200:
            app.logger.error(
                "OpenRouter request failed: status=%s body=%s",
                response.status_code,
                response.text[:1500],
            )
            if response.status_code == 401:
                return jsonify({"error": "OpenRouter rejected the API key. Check OPENROUTER_API_KEY in Vercel."}), 500
            if response.status_code == 429:
                return jsonify({"error": "The AI service is temporarily rate-limited. Please try again shortly."}), 503
            return jsonify({"error": "The AI service is temporarily unavailable. Please try again."}), 502

        payload = response.json()
        reply = payload.get("choices", [{}])[0].get("message", {}).get("content", "")
        if not isinstance(reply, str) or not reply.strip():
            app.logger.error("OpenRouter returned no text: %s", str(payload)[:1500])
            return jsonify({"error": "The AI returned no text response. Please try again."}), 502

        return jsonify({"reply": reply.strip()})

    except requests.Timeout:
        app.logger.exception("OpenRouter request timed out")
        return jsonify({"error": "The AI took too long to respond. Please try again."}), 504
    except Exception:
        app.logger.exception("OpenRouter request failed")
        return jsonify({"error": "The assistant is temporarily unavailable. Please try again."}), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8000")), debug=False)
