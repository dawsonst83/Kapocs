#!/usr/bin/env python3
"""Kapocs indítása közvetlenül ebből a mappából, telepítés nélkül (fejlesztéshez/próbához):
    python3 inditas.py
A rendes használathoz telepítsd:  bash install.sh --autostart"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
from kapocs.main import main  # noqa: E402

sys.exit(main())
