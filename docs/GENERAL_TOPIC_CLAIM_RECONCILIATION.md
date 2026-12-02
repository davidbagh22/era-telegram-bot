# General forum topic claim reconciliation

This is a manual recovery path for an existing \`general_forum:{chat_id}:{topic}\` record whose value is exactly \`{"state":"creating"}\`. It does not create a Telegram topic, guess an ID, publish a message, or replace an already valid route.

## Before running the command

1. Use an active full administrator account in the bot's private chat.
2. Open the actual topic in the configured general forum and copy its topic link.
3. Take the thread ID from that link only after confirming it belongs to the configured general chat. The Bot API cannot verify a forum topic from a thread ID alone.
4. Do not run the command if the real topic ID is unknown or the existing route is already valid.

## Command

\`/bind_general_topic literature 26216\`

Supported keys are \`literature\`, \`notifications\`, and \`games\`. The command verifies that the configured general chat is a forum and that the bot is still a member. It then binds only an existing \`creating\` claim, rejects duplicate IDs and refuses to overwrite a valid route. The actor, topic key, chat ID and thread ID are recorded in the audit log.

## After binding

For Literature, open \`/literature_admin\` and confirm that the topic status is ready. This repair does not approve a publication: each dated issue or editorial post still requires its own exact-version approval. No missed publication is replayed automatically. If the topic ID cannot be confirmed from Telegram, leave the claim blocked and escalate for owner reconciliation.
