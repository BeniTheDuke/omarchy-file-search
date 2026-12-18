# File Search

Find files and folders in your home directory from a native Omarchy overlay. Fast fuzzy matching without indexing. 

<p align="center">
  <img height="500" alt="image" src="preview.png" />
</p>

## Usage

Type to search file and folder names. Use arrow keys or Tab to select a result.

| Shortcut    | Action                                           |
| ----------- | ------------------------------------------------ |
| Enter       | Open with the default application                |
| Shift+Enter | Reveal the item in its containing folder         |
| Ctrl+C      | Copy the full path and keep the search open      |
| Ctrl+T      | Toggle names-only / names plus document contents |
| Ctrl+H      | Include or hide hidden files and folders         |
| Escape      | Close the search                                 |

Up to 100 results are shown. Exact names come first, followed by prefix and
other literal name matches, then fuzzy matches (e.g. `nxcld` for `Nextcloud`)
and finally files matching only by content.

## Requirements

A standard Omarchy installation. No additional dependencies required. 

## Installation

```sh
omarchy plugin add https://github.com/BeniTheDuke/omarchy-file-search.git --enable
```

## Keyboard shortcut recommendation

By default, no keyboard shortcut is assigned. Add a free shortcut to `~/.config/hypr/bindings.lua`, for example:

```lua
o.bind("SUPER + CTRL + SHIFT + F", "File Search", "omarchy-shell shell toggle beni.file-search '{}'")
```

Then:

```sh
hyprctl reload
hyprctl configerrors
```

## Uninstallation

```sh
omarchy plugin remove beni.file-search
```

If you added a keyboard shortcut, remove its line from `~/.config/hypr/bindings.lua` and run `hyprctl reload`.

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
