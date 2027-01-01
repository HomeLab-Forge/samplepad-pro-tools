"""The SamplePad Pro patch. forge_patch.py is the command; image.py puts the parts together.

Data, which the code modules import (they never import each other):
    version      the build number and name: the one place they are set
    stock        addresses and constants of the stock firmware v1.1.00
    state        the patch's state in RAM: blocks, field offsets, magic numbers
    tuning       timing windows, fades, velocity curves, graduation, key holds: how it feels
    layout       where things are drawn
    font, icons  the 5x7 font; the kit tile's bitmaps
    roles        sample name -> drum role
    lessondata   the words of lesson files and the training screens' texts
    protocol     SysEx commands, status codes, event fields, settings; the log's tags

Code, each module one or more fragments of Thumb-2 source, f-strings over the data above:
    startup             version screen, ORDER.TXT, the start-up kit
    mainloop            the main loop's pass, when the play view draws
    keys                the play view's keys, the tempo repeat
    hits                velocity curve, hit tempo, place on the metronome's grid
    sensitivity         S+
    pedal               the hi-hat pedal's calibration and mode
    metronome           clicks, accent, drop-out, beat, timing window, drift
    metronome_menu      the settings on the stock metronome page
    kitlock, panmirror  Left+Right, held and short
    backlight           the pad LEDs
    playview            the tiles, and when they have changed
    titles, loading     what the tiles say
    draw                fills, outlines, bitmaps, text
    training_control    entering, keys, starting a run
    training_run        clock, scoring, graduation, demo, guide lights
    training_screens    list, mode and settings screens
    lessons             the lesson folder and file parser
    usblog              the debug log over USB MIDI
    usbdrive            USB storage mode started by command, and how it ends
    sysex_input, sysex_commands, sysex_controls, sysex_messages, sysex_events
                        receiving, the handlers, what they reach, replies, hit stream and events
    testhooks           injected keys, the screen dump

Building:
    asm          helpers for the source, literal pools, and the checks on what keystone made
    hooks        the changed sites of the stock firmware
    image        the fragments in address order, the official files, the build

Conventions of the source: a routine's comment gives its arguments (r0, r1, ...) in brackets, what it returns after `->`, and
which registers it changes when a caller relies on the others. Labels inside a routine share a prefix. Tables go through
asm.table (or carry an `end_of_` label), so that the checks do not read them as code.
"""
