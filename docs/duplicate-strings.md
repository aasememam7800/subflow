# Five string keys declared twice

`subflow_qt/strings.py` declares five keys twice. Python keeps the last value
and says nothing, so in each case the first text never reaches the screen. Line
numbers are from `be7d8ff`.

Nothing is changed by this pull request. Which text should win is a product
decision, and for two of the five the two texts say different things.

## The three that are already identical

In these three the second copy is the same text as the first, so only one copy
needs to stay and no wording changes.

| key | first | second | used at |
| --- | --- | --- | --- |
| `font_size` | 320: حجم الخط / Font size | 506: حجم الخط / Font size | `subflow_qt/pages.py:1618`, `subflow_qt/burnpanel.py:159`, `subflow_qt/pages_tools.py:881` |
| `last_run_open` | 689: افتح الفيديو المحروق / Open the burned video | 911: same | `subflow_qt/pages.py:500`, `subflow_qt/workspace.py:102,141,149` |
| `last_run_folder` | 690: افتح فولدر الفيديوهات المحروقة / Open the burned videos folder | 912: same | `subflow_qt/pages.py:499`, `subflow_qt/workspace.py:101,140,148` |

## The two where the texts differ

Both keys are reached through a map (`subflow_qt/preflight.py:301-302`,
`subflow_qt/pages_tools.py:38-39` and `:358-359`) and rendered with `tr()`, so
the live text today is the **second** one. The first one is the longer text and
the only one that names Windows Credential Manager and the Settings page.

### `engine_key_missing`

First, line 471, never shown:

> المحرك ده بيشتغل بمفتاح API، ومفيش مفتاح متسجل. حطّه في الإعدادات ← المفاتيح. مفيش أي نص اتبعت لحد الآن.
>
> That engine runs on an API key and none is saved. Add it in Settings, under keys. Nothing has been sent anywhere.

Second, line 658, shown today:

> المحرك ده بيشتغل بمفتاح، ومفيش مفتاح محفوظ. ضيفه في الإعدادات، ومفيش حاجة اتبعتت.
>
> That engine needs a key and none is saved. Add it in Settings; nothing has been sent.

Used at `subflow_qt/preflight.py:301`, `subflow_qt/pages_tools.py:38` and `:358`.
`tests/test_engines_listed.py:203,225` compares against whichever text wins, so
it follows the decision rather than pinning one.

### `engine_key_vault_failed`

First, line 473, never shown:

> المفتاح متحفظ في Windows Credential Manager، بس القبو ما اتقراش دلوقتي، فما قدرناش نتأكد إن المفتاح موجود. مفيش أي نص اتبعت لحد الآن. جرّب تاني، أو احفظ المفتاح من الإعدادات ← المفاتيح.
>
> The key is kept in Windows Credential Manager, but the vault could not be read just now, so there was no way to confirm the key is there. Nothing has been sent anywhere. Try again, or save the key again in Settings, under keys.

Second, line 660, shown today:

> فيه مفتاح محفوظ بس مقدرناش نقراه من خزنة النظام. ده مش نفس «مفيش مفتاح»: جرّب تحفظه تاني.
>
> A key is saved but the system vault could not be read. That is not the same as no key: try saving it again.

Used at `subflow_qt/preflight.py:302`, `subflow_qt/pages_tools.py:39` and `:359`.

## What is needed

For `font_size`, `last_run_open` and `last_run_folder`: nothing but agreement to
delete one copy.

For `engine_key_missing` and `engine_key_vault_failed`: which text wins. The
shorter second text is the one on screen today; the longer first text is the one
that says where the key lives and what to do next. Either answer is a one-line
change plus deleting the other copy, and the tests keep following the winner.

مراد
