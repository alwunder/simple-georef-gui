import tkinter as tk
from PIL import Image, ImageTk

def on_click(event):
    """Callback function for mouse clicks on the canvas."""
    #x, y = event.x, event.y
    x, y = canvas_to_image_cords(canvas=canvas, x=event.x, y=event.y, image=photo_image,
                                 tagOrId='img')  # Can also pass img_tag as tagOrId
    print(f"Image x,y: {int(x)}, {int(y)} (Canvas x,y: {event.x}, {event.y})")
    # You can also display these coordinates on the GUI, e.g., in a Label
    coord_label.config(text=f"Image x,y: {int(x)}, {int(y)} (Canvas x,y: {event.x}, {event.y})")


def canvas_to_image_cords(canvas: tk.Canvas, x: int, y: int, image: tk.PhotoImage, tagOrId=''):
    anchor = 'center'
    if tagOrId:
        anchor = canvas.itemcget(tagOrId, 'anchor')

    w, h = canvas.winfo_reqwidth(), canvas.winfo_reqheight()

    if anchor == 'center':
        img_xpos, img_ypos = image.width() / 2, image.height() / 2
        start_x, start_y = img_xpos - w / 2, img_ypos - h / 2
    elif anchor == 'nw':
        start_x, start_y = 0, 0

    req_x, req_y = start_x + x, start_y + y

    return req_x, req_y


# Create the main window
root = tk.Tk()
root.title("Image Coordinate Viewer")

# Create a Canvas widget
canvas = tk.Canvas(root, width=600, height=400, bg="white")
canvas.pack()

# Load and display the image
try:
    #image_path = r"C:\PyCharmProjects\manual_image_annotation1\data\img_plg5.png"  # Replace with your image file path
    image_path = r"C:\GIS\TOOLS\PyCharmProjects\SimpleGeorefGUI\manual_image_annotation1\data\img_plg5.png"  # Replace with your image file path
    original_image = Image.open(image_path)
    photo_image = ImageTk.PhotoImage(original_image)
    canvas.create_image(0, 0, anchor=tk.CENTER, image=photo_image, tag='img')
except FileNotFoundError:
    print(f"Error: Image file '{image_path}' not found.")
    root.destroy()
    exit()

# Create a label to display coordinates
coord_label = tk.Label(root, text="Click on the image to get coordinates", font=("Arial", 12))
coord_label.pack()

# Bind the left mouse button click event to the on_click function
canvas.bind("<Button-1>", on_click)

# Start the Tkinter event loop
root.mainloop()