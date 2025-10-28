# img_viewer.py

import PySimpleGUI as sg
import os.path
from subprocess import call

# First the window layout in 2 columns

file_list_column = [
    [
        sg.Text("Image Folder"),
        sg.In(size=(25, 1), enable_events=True, key="-FOLDER-"),
        sg.FolderBrowse(),
    ],
    [
        sg.Listbox(
            values=[], enable_events=True, size=(40, 20), key="-FILE LIST-"
        )
    ],
]

# For now will only show the name of the file that was chosen
image_viewer_column = [
    [sg.Text("Choose an image from list on left:")],
    [sg.Text(size=(40, 1), key="-TOUT-")],
    [sg.Image(key="-IMAGE-")],
]

# ----- Full layout -----
layout = [
    [
        sg.Column(file_list_column),
        sg.VSeperator(),
        sg.Column(image_viewer_column),
    ]
]

window = sg.Window("Image Viewer", layout)

# Set up parameters
newfilename = ""

# Run the Event Loop
while True:
    event, values = window.read()
    if event == "Exit" or event == sg.WIN_CLOSED:
        break
    # Folder name was filled in, make a list of files in the folder
    if event == "-FOLDER-":
        folder = values["-FOLDER-"]
        try:
            # Get list of files in folder
            file_list = os.listdir(folder)
        except:
            file_list = []

        fnames = [
            f
            for f in file_list
            if os.path.isfile(os.path.join(folder, f))
            and f.lower().endswith((".pdf"))
        ]
        window["-FILE LIST-"].update(fnames)
    elif event == "-FILE LIST-":  # A file was chosen from the listbox
        try:
            if (newfilename != "") and (os.path.exists(newfilename)):
                os.remove(newfilename)
            else:
                print("The file does not exist")

            filename = os.path.join(
                values["-FOLDER-"], values["-FILE LIST-"][0]
            )
            window["-TOUT-"].update(filename)
            # make a thumbnail of the PDF using gm
            root_dir = os.path.split(filename)[0]
            file = os.path.split(filename)[1]
            cmd = ("gm convert \"" + str(filename) + "[0]\" -trim -resize 240x240 \"" + root_dir + os.sep + file[:-5] + ".png\"")
            print(cmd)
            call(cmd, shell=False)
            newfilename = root_dir + os.sep + file[:-5] + ".png"
            window["-IMAGE-"].update(filename=newfilename)

        except:
            if os.path.exists(newfilename):
                os.remove(newfilename)
            else:
                print("The file does not exist")
            pass

if os.path.exists(newfilename):
    os.remove(newfilename)
else:
    print("The file does not exist")

window.close()
