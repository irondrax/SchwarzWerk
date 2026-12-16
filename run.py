import multiprocessing
import sys

if __name__ == "__main__":
    # Nötig für die parallele Texterkennung in der EXE (Hilfsprozesse starten die EXE erneut)
    multiprocessing.freeze_support()
    import overlay_loader
    overlay_loader.activate(sys.argv)  # gilt auch für Hilfsprozesse
    try:
        from schwarzwerk.app import main
    except Exception:  # Hotfix defekt/unpassend -> ohne Hotfix starten statt abzustürzen
        overlay_loader.deactivate()
        from schwarzwerk.app import main
    main()
