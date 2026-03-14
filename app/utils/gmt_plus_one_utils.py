#app/utils/gmt_plus_one.py

"""
GMT+1 Helper Utility

This module provides a helper function to obtain the current datetime adjusted to GMT+1.
"""

from datetime import datetime, timezone, timedelta

def get_current_gmt_plus_one() -> datetime:
    """
    Returns the current datetime adjusted to the GMT+1 timezone.

    The GMT+1 timezone is defined using a fixed offset of 1 hour ahead of UTC.

    Returns:
        datetime: The current datetime in GMT+1.
    """
    # Define the GMT+1 timezone using a fixed offset of +1 hour from UTC.
    gmt_plus_one = timezone(timedelta(hours=1))
    
    # Get the current time in GMT+1 and return it.
    return datetime.now(gmt_plus_one)



