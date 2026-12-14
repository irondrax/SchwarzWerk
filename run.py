import multiprocessing

if __name__ == "__main__":
    # Nötig für die parallele Texterkennung in der EXE (Hilfsprozesse starten die EXE erneut)
    multiprocessing.freeze_support()
    from schwarzwerk.app import main
    main()
