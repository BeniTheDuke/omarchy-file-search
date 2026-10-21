# File Search

Find files and folders from a native Omarchy overlay, using GNOME LocalSearch's
existing index. The interface follows your Omarchy theme.

<p align="center">
  <img height="500" alt="image" src="https://github.com/user-attachments/assets/38f591e8-02fd-4e81-b8d5-398b746e4b81" />
</p>

## Usage

Type to search file and folder names. Use the arrow keys to select a result,
Page Up/Down to move through results, or click an item to open it.

| Shortcut    | Action                                           |
| ----------- | ------------------------------------------------ |
| Enter       | Open with the default application                |
| Shift+Enter | Reveal the item in its containing folder         |
| Ctrl+C      | Copy the full path and keep the search open      |
| Ctrl+T      | Toggle names-only / names plus document contents |
| Escape      | Close the search                                 |

Each opening starts in names-only mode. You can also click the mode label to
include document contents. Shift-click reveals an item just like Shift+Enter.

Searches respect LocalSearch's indexed locations and exclusions. Content
matching depends on the text LocalSearch has extracted; files without indexed
text cannot produce content matches. No separate index is created.

Results are limited to 100. Exact names rank before prefixes and other name
matches, followed by content-only results. Refine broad searches to find more
specific matches.


## Requirements

A current, standard Omarchy installation.  
File Search uses GNOME LocalSearch, which is installed with Omarchy's 
file manager. Search results depend on which folders LocalSearch has indexed. 
If expected files are missing, check with
`localsearch status`.

## Installation

Run this in a terminal inside your Omarchy desktop session:

```sh
omarchy plugin add https://github.com/BeniTheDuke/omarchy-file-search.git --enable
```

Omarchy installs the repository under
`~/.config/omarchy/plugins/beni.file-search/`, using the plugin ID from
`manifest.json`. The repository name and plugin ID intentionally differ.

Open the search with:

```sh
omarchy-shell shell toggle beni.file-search '{}'
```

Installation enables the plugin. Keyboard shortcuts and application-finder
entries are optional and must be configured separately as described below.

## Keyboard shortcut (optional)

Add a free shortcut to `~/.config/hypr/bindings.lua`, for example:

```lua
o.bind("SUPER + CTRL + SHIFT + F", "File Search", "omarchy-shell shell toggle beni.file-search '{}'")
```

Check your existing bindings before choosing a key combination. After editing:

```sh
hyprctl reload
hyprctl configerrors
```

## Updates and removal

For an installation made with `omarchy plugin add`:

```sh
omarchy plugin update beni.file-search
```

Disable or remove the plugin with:

```sh
omarchy plugin disable beni.file-search
# Or uninstall:
omarchy plugin remove beni.file-search
```

Remove any shortcut and desktop entry you added yourself separately. If you
work from a development checkout in a differently named folder, use Git in that
checkout to update it instead of the ID-based update command.

## License

Copyright (c) 2026 Benjamin Herzog. See [LICENSE](LICENSE) for the full terms.

- Private and professional use, including use in paid work, is allowed.
- You may modify the plugin and redistribute it free of charge, retaining the
  copyright notices and the same license terms. Identify your modifications.
- Selling the plugin or modified versions, or charging for access or usage
  rights, is not allowed. Charging for genuine support or other services is
  allowed under the conditions in the license.
- Warranty and liability are excluded to the extent permitted by applicable
  law. No maintenance or support commitment is made.

This is a **source-available plugin under custom license terms**, not an
OSI-approved open-source license. This summary does not replace the LICENSE.
