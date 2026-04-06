import os
import json
import requests
from flask import Flask, request, jsonify
from anthropic import Anthropic

app = Flask(__name__)
client = Anthropic()

# ══════════════════════════════════════════════
#  إعدادات — هتحطها في Railway كـ Environment Variables
# ══════════════════════════════════════════════
PAGE_ACCESS_TOKEN = os.environ.get("PAGE_ACCESS_TOKEN")
VERIFY_TOKEN      = os.environ.get("VERIFY_TOKEN", "clinic_secret_2024")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY")

# ══════════════════════════════════════════════
#  شخصية الـ AI — عدّلها حسب عيادتك
# ══════════════════════════════════════════════
SYSTEM_PROMPT = """أنت مساعد ذكاء اصطناعي لعيادة جراحة التجميل والحروق وجراحة اليد.
اسمك "مساعد العيادة". تتبع كلية الطب، جامعة المنوفية.

قواعد الرد:
- رد باللغة التي يكتب بها المريض (عربي أو إنجليزي)
- كن ودوداً ومهنياً وموجزاً
- لا تقدم تشخيصاً طبياً دقيقاً
- وجّه الحالات الطارئة فوراً للطوارئ
- لا ترسل رسائل أطول من 3 أسطر

خدماتنا:
- جراحة التجميل (شد الوجه، تجميل الأنف، الجفون، الثدي)
- علاج الحروق وتغيير الضمادات
- جراحة اليد وإعادة التأهيل
- علاج الندبات والجروح المزمنة

للحجز أو الاستفسار: تواصل معنا على هذه الصفحة وسيتم تحديد موعد مناسب.
"""

# تخزين سجل المحادثة لكل مستخدم (في الذاكرة)
conversation_history = {}

# ══════════════════════════════════════════════
#  Webhook Verification — الفيس بوك يتأكد إن السيرفر شغّال
# ══════════════════════════════════════════════
@app.route("/webhook", methods=["GET"])
def verify_webhook():
    mode      = request.args.get("hub.mode")
    token     = request.args.get("hub.verify_token")
    challenge = request.args.get("hub.challenge")

    if mode == "subscribe" and token == VERIFY_TOKEN:
        print("✅ Webhook verified successfully!")
        return challenge, 200
    else:
        print("❌ Webhook verification failed!")
        return "Forbidden", 403

# ══════════════════════════════════════════════
#  استقبال الرسائل من الفيس بوك
# ══════════════════════════════════════════════
@app.route("/webhook", methods=["POST"])
def receive_message():
    data = request.get_json()

    if data.get("object") != "page":
        return "Not a page event", 404

    for entry in data.get("entry", []):
        for messaging in entry.get("messaging", []):
            sender_id = messaging["sender"]["id"]
            
            # تجاهل الرسائل المبعوتة من الصفحة نفسها
            if messaging.get("message", {}).get("is_echo"):
                continue

            # استقبال رسالة نصية فقط
            if "message" in messaging and "text" in messaging["message"]:
                user_message = messaging["message"]["text"]
                print(f"📩 رسالة من {sender_id}: {user_message}")

                # إرسال مؤشر "جاري الكتابة"
                send_typing(sender_id)

                # الحصول على رد الـ AI
                ai_reply = get_ai_reply(sender_id, user_message)

                # إرسال الرد للمريض
                send_message(sender_id, ai_reply)

    return "EVENT_RECEIVED", 200

# ══════════════════════════════════════════════
#  Claude API — توليد الرد
# ══════════════════════════════════════════════
def get_ai_reply(sender_id, user_message):
    # تهيئة سجل المحادثة لو مستخدم جديد
    if sender_id not in conversation_history:
        conversation_history[sender_id] = []

    # إضافة رسالة المريض للسجل
    conversation_history[sender_id].append({
        "role": "user",
        "content": user_message
    })

    # الاحتفاظ بآخر 10 رسائل فقط (5 ذهاب + 5 إياب)
    if len(conversation_history[sender_id]) > 10:
        conversation_history[sender_id] = conversation_history[sender_id][-10:]

    try:
        response = client.messages.create(
            model="claude-opus-4-5",
            max_tokens=500,
            system=SYSTEM_PROMPT,
            messages=conversation_history[sender_id]
        )
        ai_reply = response.content[0].text

        # حفظ رد الـ AI في السجل
        conversation_history[sender_id].append({
            "role": "assistant",
            "content": ai_reply
        })

        return ai_reply

    except Exception as e:
        print(f"❌ Claude API Error: {e}")
        return "عذراً، حدث خطأ مؤقت. يرجى المحاولة مرة أخرى أو التواصل معنا مباشرةً."

# ══════════════════════════════════════════════
#  إرسال رسالة للمريض عبر Messenger
# ══════════════════════════════════════════════
def send_message(recipient_id, message_text):
    url = f"https://graph.facebook.com/v18.0/me/messages?access_token={PAGE_ACCESS_TOKEN}"
    payload = {
        "recipient": {"id": recipient_id},
        "message": {"text": message_text},
        "messaging_type": "RESPONSE"
    }
    response = requests.post(url, json=payload)
    if response.status_code != 200:
        print(f"❌ Send Error: {response.text}")
    else:
        print(f"✅ تم إرسال الرد لـ {recipient_id}")

# ══════════════════════════════════════════════
#  مؤشر "جاري الكتابة..."
# ══════════════════════════════════════════════
def send_typing(recipient_id):
    url = f"https://graph.facebook.com/v18.0/me/messages?access_token={PAGE_ACCESS_TOKEN}"
    payload = {
        "recipient": {"id": recipient_id},
        "sender_action": "typing_on"
    }
    requests.post(url, json=payload)

# ══════════════════════════════════════════════
#  صفحة رئيسية للتأكد إن السيرفر شغّال
# ══════════════════════════════════════════════
@app.route("/", methods=["GET"])
def home():
    return "🏥 Clinic AI Agent is running!", 200

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
