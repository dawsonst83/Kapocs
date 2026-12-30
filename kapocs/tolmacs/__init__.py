"""Élő tolmács: a gépen szóló beszéd magyar felirattal és magyar hanggal.

A felismerő, a fordító és a beszédhang külön folyamatban, saját Python-környezetben fut (motor.py), a Kapocs csak
üzeneteket vált vele. Így a leállítása minden memóriát felszabadít, és a hibája nem viszi magával a Kapocsot."""
