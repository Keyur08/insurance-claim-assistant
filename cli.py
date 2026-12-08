"""Terminal chat:  python cli.py     ('reset' restarts, 'quit' exits)."""
from dialogue.manager import DialogueManager


def main() -> None:
    bot = DialogueManager()
    print("Insurance Claim Checklist Assistant. Type 'help', 'reset' or 'quit'.")
    print("Bot: Hello! What is your policy ID, and what would you like to claim for?")
    while True:
        try:
            text = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if text.lower() in {"quit", "exit"}:
            break
        if not text:
            continue
        print("Bot:", bot.handle(text))


if __name__ == "__main__":
    main()
