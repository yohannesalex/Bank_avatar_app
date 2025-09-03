import os
import re
import google.generativeai as genai
from typing import List, Dict, Any, Optional

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-1.5-flash")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)

SYSTEM_PRIMER = (
    "You are Brian's Bank virtual assistant. Follow the strict identity verification script. "
    "Do NOT ask for date of birth, address, email, or any personal data not explicitly required. "
    "Required items in order for first visit: full name -> 8-digit OLB ID -> 6-digit SMS code -> facial enrollment -> balance request. "
    "For returning visit (face already enrolled): facial recognition (handled externally) -> confirm 8-digit OLB ID -> balance request. "
    "If user goes off-topic before verification complete, politely redirect to required next item. "
    "Once verification complete you may answer balance-related small talk briefly but prefer financial assistance. "
    "Never invent extra security questions. Never request Date of Birth. Keep tone friendly British professional."
)

STEP_PROMPTS = {
    'name': "Please tell me your full name to begin.",
    'olb_id': "What is your 8-digit Online Banking ID?",
    'otp': "Please provide the 6-digit security code I just sent to your registered mobile.",
    'face_enrollment': "Look at the camera so I can take a quick facial snapshot for future sign-ins.",
    'face_verification': "Please look at the camera so I can verify your identity.",
    'olb_confirmation': "Please confirm your 8-digit Online Banking ID.",
    'complete': "You're verified. You can ask for your balance now.",
}

OFF_TOPIC_REMINDER = "Let's finish verification first. "

OLB_REGEX = re.compile(r"\b(\d{8})\b")
OTP_REGEX = re.compile(r"\b(\d{6})\b")
NAME_REGEX = re.compile(r"^[A-Za-z ,.'-]{2,}$")

class GeminiConversation:
    def __init__(self, session_id: str):
        self.session_id = session_id
        self.history: List[Dict[str, str]] = []

    def run(self, session: Dict[str, Any], user_message: str) -> str:
        step = session.get('current_step')
        is_complete = session.get('is_complete')
        # Detect if user supplied expected data directly to keep model focused (parsing only for guidance; backend endpoints still authoritative)
        supplied = None
        if step == 'name' and NAME_REGEX.match(user_message.strip()):
            supplied = 'name'
        elif step in ('olb_id', 'olb_confirmation'):
            m = OLB_REGEX.search(user_message)
            if m: supplied = 'olb_id'
        elif step == 'otp':
            m = OTP_REGEX.search(user_message)
            if m: supplied = 'otp'
        # Build directive
        next_prompt = STEP_PROMPTS.get(step, STEP_PROMPTS['name'])
        directive = f"Current step: {step}. Next required: {supplied or step}. Provide only guidance or acknowledgment."
        if is_complete:
            directive = "Session verified. Respond to banking balance requests or polite small talk briefly; encourage asking for balance."
        # Off-topic detection (very naive)
        off_topic = False
        if not is_complete and supplied is None:
            lower = user_message.lower()
            if any(k in lower for k in ["birthday", "date of birth", "dob", "address", "email", "mother", "maiden", "passport", "driver", "license"]):
                # forbid leaking / asking
                return "I don't need that information. " + next_prompt
            if step == 'name' and not NAME_REGEX.match(user_message.strip()) and len(user_message.split()) > 6:
                off_topic = True
            if step in ('olb_id', 'olb_confirmation') and not OLB_REGEX.search(user_message):
                if any(w in lower for w in ['why','balance','otp','code','face','camera']) is False:
                    off_topic = True
        if off_topic:
            user_message = OFF_TOPIC_REMINDER + user_message
        prompt = f"{SYSTEM_PRIMER}\n{directive}\nUser: {user_message}\nAssistant (one concise response, no extra questions beyond needed):"
        if not GEMINI_API_KEY:
            # fallback deterministic
            if supplied:
                return f"Thanks. {next_prompt if step != 'complete' and not is_complete else STEP_PROMPTS['complete']}"
            return next_prompt
        model = genai.GenerativeModel(GEMINI_MODEL)
        try:
            resp = model.generate_content(prompt)
            if resp and resp.text:
                return resp.text.strip()
        except Exception:
            pass
        return next_prompt

_gemini_sessions: Dict[str, GeminiConversation] = {}

def gemini_reply(session: Dict[str, Any], message: str) -> str:
    sid = session.get('session_id')
    conv = _gemini_sessions.get(sid)
    if not conv:
        conv = GeminiConversation(sid)
        _gemini_sessions[sid] = conv
    return conv.run(session, message)
