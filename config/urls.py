from django.urls import include, path

urlpatterns = [path("api/", include("planner.urls"))]

handler500 = "planner.views.server_error"
