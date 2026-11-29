from lxml.etree import LxmlError


def attempt(batch, source, url, action, *args):
    try:
        action(*args)
    except (ValueError, KeyError, AttributeError, TypeError, IndexError, OSError, LxmlError) as error:
        last = batch.checks[-1] if batch.checks else {}
        if not (
            last.get("source") == source
            and last.get("status") in ("failed", "blocked")
            and last.get("error") == str(error)
        ):
            batch.check(source, url, "failed", error=str(error))
