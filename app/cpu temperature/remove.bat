@echo off
rem Windows asks for permission, because reading the sensor needs a driver.
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile -ExecutionPolicy Bypass -NoExit -File \"%~dp0setup.ps1\" -Remove'"
