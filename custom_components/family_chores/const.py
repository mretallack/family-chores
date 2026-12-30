"""Constants for the Family Chores integration."""

DOMAIN = "family_chores"
NAME = "Family Chores"
VERSION = "0.3.0"

STORAGE_KEY = DOMAIN
STORAGE_VERSION = 1

SIGNAL_UPDATED = f"{DOMAIN}_updated"

EVENT_SUBMITTED = f"{DOMAIN}_submitted"
EVENT_APPROVED = f"{DOMAIN}_approved"
EVENT_REJECTED = f"{DOMAIN}_rejected"
EVENT_SCREEN_TIME_ZERO = f"{DOMAIN}_screen_time_zero"

EVENT_MOBILE_APP_ACTION = "mobile_app_notification_action"

DEFAULT_MINUTES_PER_POINT = 5
DEFAULT_APPROVE_BONUS = 2

REPEAT_ONCE = "one_off"
REPEAT_DAILY = "daily"
REPEAT_WEEKDAYS = "weekdays"
REPEAT_TEMPLATE = "template"
REPEATS = (REPEAT_ONCE, REPEAT_DAILY, REPEAT_WEEKDAYS, REPEAT_TEMPLATE)

REASON_CHORE = "chore"
REASON_EARLY_BONUS = "early_bonus"
REASON_PARENT_BONUS = "parent_bonus"
REASON_SCREEN_TIME = "screen_time"
REASON_ADJUSTMENT = "adjustment"

STATUS_PENDING = "pending"
STATUS_APPROVED = "approved"
STATUS_REJECTED = "rejected"

ACTION_APPROVE = "family_chores_approve"
ACTION_APPROVE_BONUS = "family_chores_approve_bonus"
ACTION_REJECT = "family_chores_reject"

PANEL_CHILD_URL = "family-chores"
PANEL_PARENT_URL = "family-chores-parents"
PANEL_CHILD_ELEMENT = "family-chores-child-panel"
PANEL_PARENT_ELEMENT = "family-chores-parent-panel"
STATIC_URL_PATH = "/family_chores_static"

BUY_PACKS = (10, 20, 30)
