-- Bedienprüfung ausschließlich einer ausdrücklich angegebenen eigenen Testinstanz.
on run arguments
    set targetPid to item 1 of arguments as integer
    with timeout of 5 seconds
        tell application "System Events"
            set targetProcess to first application process whose unix id is targetPid
            tell targetProcess
                set frontmost to true
                if not (exists window 1) then error "Die Testinstanz hat kein sichtbares Fenster."
                set windowTitle to name of window 1
                if not (exists menu bar item "Ablage" of menu bar 1) then error "Das native Ablage-Menü fehlt."
                if not (exists menu bar item "Hilfe" of menu bar 1) then error "Das native Hilfe-Menü fehlt."
                click menu bar item "Hilfe" of menu bar 1
                if not (exists menu item "Erste Schritte mit Modelllager..." of menu 1 of menu bar item "Hilfe" of menu bar 1) then error "Der Hilfe-Einstieg fehlt."
                click menu item "Erste Schritte mit Modelllager..." of menu 1 of menu bar item "Hilfe" of menu bar 1
                delay 0.3
                key code 53
                keystroke "n" using command down
                delay 0.3
                set sourceElements to entire contents of window 1
                set textFieldCount to 0
                repeat with elementReference in sourceElements
                    try
                        if role of elementReference is "AXTextField" then set textFieldCount to textFieldCount + 1
                    end try
                end repeat
                if textFieldCount is 0 then error "Der Downloaddialog wurde nicht über das Tastaturkürzel geöffnet."
                key code 53
                keystroke "2" using command down
                delay 0.2
                keystroke "1" using command down
                return "Fenster: " & windowTitle & "; native Menüs, Hilfe und Download-Kürzel geprüft; Eingabefelder: " & textFieldCount
            end tell
        end tell
    end timeout
end run
