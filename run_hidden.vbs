Set WshShell = CreateObject("WScript.Shell")
WshShell.CurrentDirectory = "D:\Project Anti\Scraping-Tool"
WshShell.Run """C:\Users\Admin\AppData\Local\Programs\Python\Python312\pythonw.exe"" ""D:\Project Anti\Scraping-Tool\service_watchdog.py""", 0, False
