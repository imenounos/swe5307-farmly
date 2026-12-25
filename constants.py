"""Application-wide constants shared across routes and templates."""

DELIVERY_FEE = 3.00

CATEGORIES = (
    "Olive Oil & Honey",
    "Vegetables",
    "Dairy",
    "Fruits",
    "Bakery",
)

ROLE_HOME_ENDPOINTS = {
    "member": "pages.member_browse",
    "producer": "pages.producer_dashboard",
    "transporter": "pages.transporter_dashboard",
    "admin": "pages.admin_users_page",
}

DEFAULT_LATITUDE = 37.9838
DEFAULT_LONGITUDE = 23.7275
