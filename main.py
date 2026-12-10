"""Main voice assistant application."""
import sys

# Windows consoles often use a legacy codepage (e.g. cp874 for Thai); force UTF-8
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import config
from stt import listen_and_transcribe
from llm import VoiceAssistantLLM
from tts import speak


def respond(assistant: VoiceAssistantLLM, text: str) -> None:
    """Send text to the LLM, print the reply and speak it."""
    print("\n🤔 Thinking...")
    try:
        reply = assistant.chat(text)
    except RuntimeError as e:
        print(f"❌ {e}")
        return

    print(f"💬 Assistant: {reply}")
    print("\n🔊 Speaking...")
    try:
        speak(reply)
    except KeyboardInterrupt:
        print("\n⏹️  Speech skipped")


def voice_turn(assistant: VoiceAssistantLLM) -> None:
    """Record from the mic, transcribe, and respond."""
    print("\n🎙️  Listening...")
    try:
        transcript = listen_and_transcribe()
    except KeyboardInterrupt:
        print("\n⏹️  Recording cancelled")
        return
    except Exception as e:
        print(f"❌ {e}")
        return

    if not transcript:
        print("⚠️  No speech detected")
        return

    print(f"📝 You said: {transcript}")
    respond(assistant, transcript)


def main() -> None:
    print("=" * 60)
    print("🎙️  AI Voice Assistant")
    print("=" * 60)
    print(f"STT Model: {config.LOCAL_STT_MODEL} (faster-whisper, local CPU)")
    print(f"LLM Model: {config.LLM_MODEL} (Gemini)")
    print(f"TTS Engine: {config.TTS_ENGINE} (edge-tts / Windows voices)")
    print("=" * 60)
    print()

    try:
        config.validate_config()
    except ValueError as e:
        print(f"❌ Configuration error:\n{e}")
        sys.exit(1)

    print("🤖 Initializing Gemini LLM...")
    assistant = VoiceAssistantLLM()
    print("✅ Ready!\n")

    print("Instructions:")
    print("  - Press Enter to start recording, press any key to stop")
    print("  - Or type a command and press Enter")
    print("  - 'reset' clears conversation history")
    print("  - 'quit' / 'exit' / 'q' (or Ctrl+C) to stop")

    while True:
        try:
            user_input = input("\n🎤 Press Enter to speak, or type a command: ").strip()
            command = user_input.lower()

            if not user_input:
                voice_turn(assistant)
            elif command in ("quit", "exit", "q"):
                print("\n👋 Goodbye!")
                break
            elif command == "reset":
                assistant.reset_conversation()
            else:
                respond(assistant, user_input)

        except (KeyboardInterrupt, EOFError):
            print("\n\n👋 Goodbye!")
            break
        except Exception as e:
            print(f"\n❌ Unexpected error: {e}")
            import traceback
            traceback.print_exc()


if __name__ == "__main__":
    main()
