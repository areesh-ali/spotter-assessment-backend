from datetime import datetime

from django import forms

DEPARTURE_FORMAT = "%Y-%m-%dT%H:%M"
MIN_YEAR = 2000
MAX_YEAR = 2100
MAX_LOAD_LB = 80000
INTERVALS_MI = (10, 25, 50)


class PlanForm(forms.Form):
    origin_lat = forms.FloatField(min_value=-90, max_value=90)
    origin_lon = forms.FloatField(min_value=-180, max_value=180)
    dest_lat = forms.FloatField(min_value=-90, max_value=90)
    dest_lon = forms.FloatField(min_value=-180, max_value=180)
    departure = forms.CharField()
    load_lb = forms.IntegerField(min_value=0, max_value=MAX_LOAD_LB)
    interval_mi = forms.TypedChoiceField(choices=[(i, i) for i in INTERVALS_MI], coerce=int)

    def clean_departure(self):
        try:
            departure = datetime.strptime(self.cleaned_data["departure"], DEPARTURE_FORMAT)
        except ValueError:
            raise forms.ValidationError("Enter a date and time.")
        if not MIN_YEAR <= departure.year <= MAX_YEAR:
            raise forms.ValidationError(f"Enter a year from {MIN_YEAR} to {MAX_YEAR}.")
        return departure

    def clean(self):
        data = super().clean()
        origin = data.get("origin_lat"), data.get("origin_lon")
        destination = data.get("dest_lat"), data.get("dest_lon")
        if None not in origin and origin == destination:
            self.add_error("dest_lat", "Destination must differ from the origin.")
        return data
