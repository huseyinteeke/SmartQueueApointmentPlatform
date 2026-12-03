from flask import Blueprint, abort, render_template, request

from app.db import query

bp = Blueprint("users", __name__,)


