import os, re, shutil, subprocess, sys, time, webbrowser
from urllib.parse import quote_plus

import sounddevice as sd
import speech_recognition as sr
from google import genai
from google.genai import types

APPS = {"notepad": "notepad", "calculator": "calc", "paint": "mspaint"}
PROJECTS = os.path.expanduser(r"~\JarvisProjects")
SEARCH = {
    "google": "https://www.google.com/search?q=",
    "youtube": "https://www.youtube.com/results?search_query=",
    "wiki": "https://en.wikipedia.org/w/index.php?search=",
    "paper": "https://scholar.google.com/scholar?q=",
}

client = genai.Client(http_options=types.HttpOptions(timeout=60000))
chat = client.chats.create(model="gemini-3.6-flash")
recognizer = sr.Recognizer()
voice = None


def stop_speaking():
    if voice and voice.poll() is None:
        voice.kill()


def speak(text):
    global voice
    stop_speaking()
    clean = text.replace("*", "").replace("#", "").replace("`", "")
    clean = clean.encode("ascii", "ignore").decode()
    script = ("Add-Type -AssemblyName System.Speech; "
              "(New-Object System.Speech.Synthesis.SpeechSynthesizer)"
              ".Speak([Console]::In.ReadToEnd())")
    voice = subprocess.Popen(
        ["powershell", "-NoProfile", "-Command", script],
        stdin=subprocess.PIPE, text=True)
    voice.stdin.write(clean)
    voice.stdin.close()


def listen(seconds=5, quiet=False):
    stop_speaking()
    try:
        if not quiet:
            print("Listening...")
        data = sd.rec(int(seconds * 16000), samplerate=16000,
                      channels=1, dtype="int16")
        sd.wait()
        audio = sr.AudioData(data.tobytes(), 16000, 2)
        text = recognizer.recognize_google(audio, language="en-IN")
        print("You said:", text)
        return text
    except sr.UnknownValueError:
        if not quiet:
            print("I didn't catch that.")
    except Exception as e:
        print("Mic error:", e)
    return ""


def ask(question):
    for attempt in range(3):
        try:
            reply = chat.send_message(question)
            print("Jarvis:", reply.text)
            speak(reply.text or "")
            return
        except Exception as e:
            if "503" in str(e) and attempt < 2:
                print("Server busy, retrying...")
                time.sleep(5 * (attempt + 1))
            else:
                print("AI error:", e)
                return


def code(name):
    path = os.path.join(PROJECTS, os.path.basename(name))
    os.makedirs(path, exist_ok=True)
    vscode = shutil.which("code")
    if vscode:
        subprocess.Popen([vscode, path])
    else:
        print("VS Code not found. Opening the folder.")
        os.startfile(path)


def run(text):
    action, _, rest = text.partition(" ")
    action = action.lower()

    if not action:
        return True
    elif action == "open" and rest.lower() in APPS:
        speak("Opening " + rest)
        os.startfile(APPS[rest.lower()])
    elif action == "code" and rest:
        code(rest)
    elif action == "play" and rest:
        song = re.sub(r"\s+(in|on)\s+youtube$", "", rest, flags=re.IGNORECASE)
        speak("Searching YouTube for " + song)
        webbrowser.open(SEARCH["youtube"] + quote_plus(song))
    elif action in SEARCH and rest:
        webbrowser.open(SEARCH[action] + quote_plus(rest))
    elif action == "ask" and rest:
        ask(rest)
    elif action == "stop":
        stop_speaking()
    elif action == "exit":
        stop_speaking()
        return False
    else:
        ask(text)
    return True


def wait_for_speech():
    # Don't listen while Jarvis is talking, or it will hear itself
    if voice:
        voice.wait()


def wake_mode():
    print('Say "Jarvis" and then your command. Press Ctrl+C to quit.')
    while True:
        wait_for_speech()
        heard = listen(4, quiet=True)
        match = re.search(r"\bjarvis\b[,.!?]?\s*(.*)", heard, re.IGNORECASE)
        if not match:
            continue
        command = match.group(1).strip()
        if not command:
            speak("Yes?")
            wait_for_speech()
            command = listen(6)
        if not run(command):
            break


def typing_mode():
    while True:
        text = input("You (Enter to speak): ").strip()
        if not text:
            text = listen()
        if not run(text):
            break


try:
    if "wake" in sys.argv:
        wake_mode()
    else:
        typing_mode()
except KeyboardInterrupt:
    stop_speaking()
    print("\nGoodbye!")