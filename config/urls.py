from django.urls import path, include
from orders import views

urlpatterns = [
    path("api/orders/summary-slow/", views.summary_slow),
    path("api/orders/summary/", views.summary_fast),
    path("silk/", include("silk.urls", namespace="silk")),
]
