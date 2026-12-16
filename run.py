import multiprocessing
import sys

if __name__ == "__main__":
    # Nötig für die parallele Texterkennung in der EXE (Hilfsprozesse starten die EXE erneut)
    multiprocessing.freeze_support()
    import overlay_loader
    overlay_loader.activate(sys.argv)  # gilt auch für Hilfsprozesse
    from schwarzwerk.app import main
    main()
