"""Process settings for local Git inspection."""

import os


def local_git_environment():
    # Deny transport on older Git versions that ignore lazy-fetch suppression.
    return dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="")
