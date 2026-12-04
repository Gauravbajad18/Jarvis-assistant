import os, re, shutil, subprocess, sys, time, webbrowser
from urllib.parse import quote_plus
from urllib.request import Request, urlopen

import sounddevice as sd
import speech_recognition as sr
from google import genai
from google.genai import types

APPS = {
    "notepad": "notepad",
    "calculator": "calc",
    "paint": "mspaint",
    "chrome": "chrome",
}
# Where "open <name>" looks for your files and folders
HOME = os.path.expanduser("~")
SEARCH_DIRS = [os.path.join(base, folder)
               for base in (HOME, os.path.join(HOME, "OneDrive"))
               for folder in ("Desktop", "Documents", "Downloads",
                              "Pictures", "Music", "Videos", "JarvisProjects")]
SKIP_DIRS = {"node_modules", "__pycache__", "venv", "env"}
CODE_FILES = {".py", ".java", ".c", ".cpp", ".h", ".js", ".ts", ".html",
              ".css", ".sql", ".json", ".md", ".ipynb"}
# Only these open directly. Anything else is just shown in its folder.
SAFE_FILES = {".pdf", ".txt", ".docx", ".doc", ".pptx", ".ppt", ".xlsx",
              ".xls", ".csv", ".jpg", ".jpeg", ".png", ".mp3", ".mp4", ".mkv"}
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


def make_notes(topic):
    topic = topic.strip(" .!?")
    print("Making notes on", topic, "...")
    prompt = ("Write short study notes for a first-year computer engineering "
              "student on: " + topic + ". Include a definition, key points, "
              "one example and 3 practice questions.")
    try:
        text = client.models.generate_content(
            model="gemini-3.6-flash", contents=prompt).text
        if not text:
            print("The AI returned nothing. Try again.")
            return
        folder = os.path.join(HOME, "Documents", "JarvisNotes")
        os.makedirs(folder, exist_ok=True)
        name = re.sub(r"[^\w\- ]", "", topic).strip()[:50] or "notes"
        path = os.path.join(folder, name + ".md")
        with open(path, "a", encoding="utf-8") as f:
            f.write(text + "\n\n")
        print("Saved:", path)
        speak("Notes saved")
        open_path(path)
    except Exception as e:
        print("Could not make notes:", e)
        speak("I could not make the notes")


def play(song):
    search_url = SEARCH["youtube"] + quote_plus(song)
    try:
        request = Request(search_url, headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(request, timeout=10) as response:
            page = response.read().decode("utf-8", "ignore")
        # The first video listed in the search results
        found = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})"', page)
    except OSError as e:
        print("Could not reach YouTube:", e)
        found = None
    if found:
        speak("Playing " + song)
        webbrowser.open("https://www.youtube.com/watch?v=" + found.group(1))
    else:
        speak("Here are the search results for " + song)
        webbrowser.open(search_url)


def code(name):
    path = os.path.join(PROJECTS, os.path.basename(name))
    os.makedirs(path, exist_ok=True)
    open_path(path)


def simplify(name):
    return re.sub(r"[\W_]+", "", name.lower())


def find_items(name):
    # "dot" lets you say "main dot py"
    wanted = simplify(re.sub(r"\s+dot\s+", ".", name, flags=re.IGNORECASE))
    exact, partial = [], []
    if not wanted:
        return []
    for top in SEARCH_DIRS:
        for root, dirs, files in os.walk(top):
            dirs[:] = [d for d in dirs
                       if d not in SKIP_DIRS and not d.startswith(".")]
            for item in dirs + files:
                full = simplify(item)
                stem = simplify(os.path.splitext(item)[0])
                if wanted in (full, stem):
                    exact.append(os.path.join(root, item))
                elif wanted in full:
                    partial.append(os.path.join(root, item))
    return exact or partial


def open_path(path):
    ext = os.path.splitext(path)[1].lower()
    vscode = shutil.which("code")
    if os.path.isdir(path) or ext in CODE_FILES:
        if vscode:
            subprocess.Popen([vscode, path])
        elif os.path.isdir(path):
            os.startfile(path)
        else:
            print("VS Code not found.")
    elif ext in SAFE_FILES:
        os.startfile(path)
    else:
        print("For safety I won't run this file. Opening its folder.")
        os.startfile(os.path.dirname(path))


def open_item(name):
    key = name.lower().strip(" .!?")
    key = re.sub(r"^(my |the )?(file |folder )?", "", key)
    try:
        if key in ("vs code", "vscode", "visual studio code"):
            vscode = shutil.which("code")
            if vscode:
                subprocess.Popen([vscode])
            else:
                print("VS Code not found.")
            return
        if key in APPS:
            speak("Opening " + key)
            os.startfile(APPS[key])
            return
        print("Searching for", key, "...")
        matches = find_items(key)[:5]
        if not matches:
            print("Nothing found with that name.")
            speak("I could not find " + key)
            return
        choice = matches[0]
        if len(matches) > 1:
            for number, path in enumerate(matches, 1):
                print(number, path)
            speak("I found more than one. Type the number.")
            picked = input("Number (Enter to cancel): ").strip()
            if picked not in [str(n) for n in range(1, len(matches) + 1)]:
                return
            choice = matches[int(picked) - 1]
        speak("Opening " + os.path.basename(choice))
        open_path(choice)
    except OSError as e:
        print("Could not open it:", e)


def run(text):
    action, _, rest = text.partition(" ")
    action = action.lower()

    if not action:
        return True
    elif action == "open" and rest:
        open_item(rest)
    elif action == "make" and rest.lower().startswith("notes on "):
        make_notes(rest[len("notes on "):])
    elif action == "code" and rest:
        code(rest)
    elif action == "play" and rest:
        song = re.sub(r"\s+(in|on)\s+youtube$", "", rest, flags=re.IGNORECASE)
        play(song)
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