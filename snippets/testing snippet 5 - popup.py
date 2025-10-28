import tkinter as tk

def open_popup_with_entry():
    """Opens a Toplevel window containing an Entry widget."""
    popup_window = tk.Toplevel(root)  # Create a Toplevel window as a child of root
    popup_window.title("Enter Text")

    # Create a Label and Entry widget inside the popup window
    label = tk.Label(popup_window, text="Please enter your name:")
    label.pack(padx=10, pady=5)

    entry = tk.Entry(popup_window, width=30)
    entry.pack(padx=10, pady=5)

    def get_entry_value():
        """Retrieves the text from the Entry widget and closes the popup."""
        entered_text = entry.get()
        print(f"Text entered: {entered_text}")
        popup_window.destroy()  # Close the popup window

    # Create a Button to submit the entry and close the popup
    submit_button = tk.Button(popup_window, text="Submit", command=get_entry_value)
    submit_button.pack(pady=5)

# Create the main application window
root = tk.Tk()
root.title("Main Window")

# Button in the main window to open the popup
open_button = tk.Button(root, text="Open Popup", command=open_popup_with_entry)
open_button.pack(padx=20, pady=20)

root.mainloop()