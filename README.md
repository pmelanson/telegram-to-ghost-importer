# telegram-to-ghost-importer
Convert a telegram chat export to a format importable by Ghost blogs

# Usage
No modules beyond the standard library needed! So just:

```
$ python3 main.py 'path/to/Telegram Desktop/ChatExport_' authour@example.com
```

See `--help` for more options.

# Contributing
If Telegram or Ghost change their schema/format and this breaks, I'd welcome fixes :)

In particular, I didn't have a use for raw files, nor a way to test them, so if you
want to add that functionality somehow feel free to hack it in and make a pull
request!
