#!/usr/bin/env python
# manage.py — Django's CLI entrypoint. Think of it as the project's "npm run":
# every admin task goes through it: `runserver`, `migrate`, `test`, our `seed`, etc.
import os
import sys

if __name__ == "__main__":
    # Tell Django which settings module to load (like NODE_ENV pointing at a config file)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    from django.core.management import execute_from_command_line
    execute_from_command_line(sys.argv)  # dispatches to the subcommand you typed
