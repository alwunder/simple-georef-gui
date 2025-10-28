import tkinter as tk
from PIL import Image, ImageTk

root = tk.Tk()
root['bg'] = 'black'


def callback(e):
    x,y = canvas_to_image_cords(canvas=canvas, x=e.x, y=e.y, image=img, tagOrId='img') # Can also pass img_tag as tagOrId
    print(x,y)


def canvas_to_image_cords(canvas: tk.Canvas, x: int, y: int, image: tk.PhotoImage, tagOrId=''):
    anchor = 'center'
    if tagOrId:
        anchor = canvas.itemcget(tagOrId, 'anchor')
    
    w, h = canvas.winfo_reqwidth(), canvas.winfo_reqheight()
    
    if anchor == 'center':
        img_xpos, img_ypos = image.width()/2, image.height()/2
        start_x, start_y = img_xpos-w/2, img_ypos-h/2
    elif anchor == 'nw':
        start_x, start_y = 0, 0

    req_x, req_y = start_x+x, start_y+y

    return req_x, req_y


img = ImageTk.PhotoImage(Image.open(r"C:\PyCharmProjects\manual_image_annotation1\data\img_plg5.png"))  # 4053x3461 pixel image
canvas = tk.Canvas(root, highlightthickness=0)
canvas.pack(padx=20, pady=20)

img_tag = canvas.create_image(0, 0, image=img, tag='img') # By default anchor is center
canvas.bind('<1>', callback)

root.mainloop()