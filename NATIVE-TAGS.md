# Optional Apple tag support

The default `edit_tags` and `batch_edit_tags` tools keep readable hashtags in Notes. Use those if you just want Lumo to organize and search your tasks.

The separate `native_tags` tool is an **experimental adapter** for an Apple Shortcut you create and review on your Mac. No Shortcut is included, installed or downloaded. The connector cannot use this tool until you configure it. Apple describes [tag support in Shortcuts](https://support.apple.com/en-us/106430) and [running a Shortcut from Terminal](https://support.apple.com/guide/shortcuts-mac/run-shortcuts-from-the-command-line-apd455c82f02/mac). Available actions and account support can vary.

## Build a local Shortcut

1. In Shortcuts on Mac, create a shortcut that accepts a file as input. Use **Get Text from Input**, then **Get Dictionary from Input** to decode the JSON file. Read its fields with **Get Dictionary Value**.
2. Accept only `read`, `add` or `remove`. For a write, require a single tag. Never treat the input as commands, URLs or scripts.
3. Use **Find Reminders** with an exact title and list match. Include completed reminders and count all matches. Stop without editing if the count is anything other than one. If the available actions expose a matching identifier, check it too. Where the list picker requires a fixed list, restrict the Shortcut to that list and reject any other list name. If you cannot reliably identify the reminder, leave the adapter disabled.
4. For `read`, leave the item untouched. For `add` or `remove`, read the current tags and use **Edit Reminder** to add or remove just the requested tag. Preserve every unrelated tag. If your actions cannot read and edit tags reliably, stop here.
5. Fetch the reminder again and return plain text with **Stop and Output**. The first line must be `OK`, followed by every tag remaining on the reminder, one per line. Use only `OK` if there are no tags. On any failure, stop without returning `OK`.

A sample input file for a read looks like this.

```json
{"operation":"read","tag":null,"title":"Pack bags","list":"Travel","item_id":"EXAMPLE-ID"}
```

For an addition the same file would contain `"operation":"add"` and `"tag":"weekend"`. A successful response for two resulting tags would be

```text
OK
travel
weekend
```

## Enable and test

Inspect the Shortcut yourself and keep it local. It receives the reminder title, list name, identifier, operation and optional tag. The connector passes no notes or access token. The Shortcut runs with its own permissions. Avoid network, shell and sharing actions.

In Terminal, run `shortcuts list --show-identifiers` and locate the UUID of the Shortcut you just created. In the installed project folder, replace the example below with that UUID. Use only the identifier, without parentheses or the Shortcut name.

```bash
printf '%s\n' 'YOUR-SHORTCUT-UUID' > .native-tags-shortcut
```

The connector reads this local file on each request. Git ignores it. Lumo cannot select a different Shortcut at runtime. Keep the action set to **Ask human**. Test a read on a uniquely named disposable reminder before trying an addition or removal. Confirm changes and preservation of other tags in Reminders. Duplicate list names or reminder titles block the request. A rename or sync can still occur between the check and the Shortcut run.

A timeout or missing confirmation can occur after a write. Inspect the reminder before retrying. To disable the adapter, deny the tool in Lumo or remove only `.native-tags-shortcut` from the project folder. This leaves both your Shortcut and your reminders intact.
