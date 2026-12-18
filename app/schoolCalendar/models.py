from django.core.exceptions import ValidationError #datecheck; provide error messages
from django.db import models

class CalendarType(models.Model): #chinese or regular calendar
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=100, unique=True) #slug links to the calendar type page on the website

    def __str__(self):
        return self.name

class EventCategory(models.Model):
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=100, unique=True)
    icon = models.CharField(max_length=8, blank=True)  #cuz the real site uses emojis?
    is_school_closed = models.BooleanField(default=False)

    class Meta:
        verbose_name_plural = "event categories" #plural name for admin panel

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
        
