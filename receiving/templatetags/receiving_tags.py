from django import template

from receiving.matching import plain

register = template.Library()
register.filter('plain', plain)
