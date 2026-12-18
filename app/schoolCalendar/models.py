from django.core.exceptions import ValidationError #datecheck; provide error messages
from django.db import models

class CalendarType(models.Model): #chinese or regular calendar
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=100, unique=True) #slug links to the calendar type page on the website

    def __str__(self):
        return self.name

class EventCategory(models.Model):
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=100, unique=True) #slug
    icon = models.CharField(max_length=8, blank=True)  #cuz the real site uses emojis?
    is_school_closed = models.BooleanField(default=False)

    class Meta:
        verbose_name_plural = "event categories" #proper plural name for admin panel

    def __str__(self):
        return f"{self.icon} {self.name}".strip() #to turn into a string you combine the icon + the name and get rid of empty space

class Location(models.Model): #can be multiple for one event
    name = models.CharField(max_length=100, unique=True) #no number room (GYM 1, CAF, etc.)
    is_in_school = models.BooleanField(default=True) #most events are in the school by default 
    room = models.CharField(max_length=20, blank=True) #number room

    def __str__(self):
        return self.name

class Event(models.Model):
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    category = models.ForeignKey(
        EventCategory, on_delete=models.PROTECT, related_name="events" #can't delete category if it has events in it
    )
    calendar_type = models.ForeignKey(
        CalendarType, on_delete=models.PROTECT, related_name="events" #can't delele calendar type if it has events in it
    )
    start_date = models.DateField(db_index=True) #single column database so we can order quicker
    end_date = models.DateField() 
    start_time = models.TimeField(null=True, blank=True)  # null = all day
    end_time = models.TimeField(null=True, blank=True)
    locations = models.ManyToManyField(Location, blank=True, related_name="events")
    is_cancelled = models.BooleanField(default=False)
    external_id = models.CharField(
        max_length=50, unique=True, null=True, blank=True
    ) #link external calendars like google calendar??
    
    class Meta:
        ordering = ["start_date", "start_time", "name"] #order by start date, then start time, then name

    def clean(self): #error handle when setting dates 
        if self.end_date < self.start_date:
            raise ValidationError("End date can't be before start date.") #error message if end date is before start date
    def __str__(self):
        return self.name
