"""
Code snippets for functions in SimpleGeorefGUI

Compiled for use in ChatGPT Codex form the internet/Google AI, etc.

"""

"""
Replace feature geometry in AGOL feature layer

To replace the feature geometry for a record in an ArcGIS Online (AGOL) feature layer with Python, you must use the edit_features() method of the FeatureLayer object from the ArcGIS API for Python. 

1. Connect to your GIS and access the feature layer. You need to establish a connection to your AGOL organization and get the specific feature layer item.
"""

from arcgis.gis import GIS
from arcgis.features import FeatureLayer
from arcgis.geometry import project, Point

def replace_feature_geom():
    # Connect to your GIS (use 'GIS("home")' if running from an ArcGIS Notebook)
    gis = GIS("https://yourportalurl.com", "your_username", "your_password")

    # Access the feature layer item using its Item ID
    item_id = "YOUR_ITEM_ID"
    item = gis.content.get(item_id)

    # Access the specific layer (index 0 for the first layer)
    feature_layer = item.layers[0] 

    """
    Query the existing feature and prepare the updated geometry. Identify the specific feature you want to update (e.g., using its OBJECTID) and define the new geometry. Ensure the new geometry's spatial reference matches that of the feature layer.
    """

    # Define the OBJECTID of the feature to be updated
    object_id_to_update = 1 

    # Query the existing feature
    # Setting as_df=False returns a FeatureSet with Feature objects
    feature_set = feature_layer.query(where=f"OBJECTID = {object_id_to_update}", as_df=False)
    original_feature = feature_set.features[0]

    # Define the new geometry (example for a point in WGS 84 - WKID 4326)
    new_coords = {"x": -118.25, "y": 34.05} # Example new coordinates (longitude, latitude)
    input_sr = 4326 # WGS 84

    # Project the new coordinates to match the feature layer's spatial reference if necessary
    # The feature layer's SR can be found in feature_layer.properties.extent.spatialReference or feature_set.spatial_reference
    layer_sr = feature_set.spatial_reference['latestWkid']

    if input_sr != layer_sr:
        projected_geometry = project(geometries=[new_coords], in_sr=input_sr, out_sr=layer_sr, gis=gis)
        new_geometry = projected_geometry[0]
    else:
        new_geometry = new_coords

    # Update the geometry of the existing feature object
    original_feature.geometry = new_geometry

    """
    Use edit_features() to apply the update. The edit_features() method accepts a list of updated Feature objects in its updates parameter.
    """

    # Create a list of the feature to be updated
    features_for_update = [original_feature]

    # Apply the updates to the feature layer
    update_results = feature_layer.edit_features(updates=features_for_update)

    # Check the results
    if update_results['updateResults'][0]['success']:
        print(f"Successfully updated geometry for feature with OBJECTID: {object_id_to_update}")
    else:
        print(f"Failed to update geometry for feature with OBJECTID: {object_id_to_update}")

"""
Key Considerations
Permissions: You must be the owner of the feature layer or an organization administrator, and editing must be enabled for the layer.
Spatial Reference: The new geometry's coordinate system must match or be projected to the feature layer's coordinate system before the update. The arcgis.geometry.project() function is useful for this purpose.
Feature Object Structure: The edit_features() method expects a list of Feature objects that contain both the updated geometry and all necessary attributes (including the OBJECTID). The method shown in Step 2 handles this by modifying the original Feature object retrieved from the layer. 
"""

"""
TkinterMapView examples/map_with_customtkinter.py

"""
import customtkinter
from tkintermapview import TkinterMapView

customtkinter.set_default_color_theme("blue")


class App(customtkinter.CTk):

    APP_NAME = "TkinterMapView with CustomTkinter"
    WIDTH = 800
    HEIGHT = 500

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.title(App.APP_NAME)
        self.geometry(str(App.WIDTH) + "x" + str(App.HEIGHT))
        self.minsize(App.WIDTH, App.HEIGHT)

        self.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.bind("<Command-q>", self.on_closing)
        self.bind("<Command-w>", self.on_closing)
        self.createcommand('tk::mac::Quit', self.on_closing)

        self.marker_list = []

        # ============ create two CTkFrames ============

        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.frame_left = customtkinter.CTkFrame(master=self, width=150, corner_radius=0, fg_color=None)
        self.frame_left.grid(row=0, column=0, padx=0, pady=0, sticky="nsew")

        self.frame_right = customtkinter.CTkFrame(master=self, corner_radius=0)
        self.frame_right.grid(row=0, column=1, rowspan=1, pady=0, padx=0, sticky="nsew")

        # ============ frame_left ============

        self.frame_left.grid_rowconfigure(2, weight=1)

        self.button_1 = customtkinter.CTkButton(master=self.frame_left,
                                                text="Set Marker",
                                                command=self.set_marker_event)
        self.button_1.grid(pady=(20, 0), padx=(20, 20), row=0, column=0)

        self.button_2 = customtkinter.CTkButton(master=self.frame_left,
                                                text="Clear Markers",
                                                command=self.clear_marker_event)
        self.button_2.grid(pady=(20, 0), padx=(20, 20), row=1, column=0)

        self.map_label = customtkinter.CTkLabel(self.frame_left, text="Tile Server:", anchor="w")
        self.map_label.grid(row=3, column=0, padx=(20, 20), pady=(20, 0))
        self.map_option_menu = customtkinter.CTkOptionMenu(self.frame_left, values=["OpenStreetMap", "Google normal",
                                                                                    "Google satellite", "USTopo",
                                                                                    "USA Topo Map", "USGS Map Indices"],
                                                                       command=self.change_map)
        self.map_option_menu.grid(row=4, column=0, padx=(20, 20), pady=(10, 0))

        self.appearance_mode_label = customtkinter.CTkLabel(self.frame_left, text="Appearance Mode:", anchor="w")
        self.appearance_mode_label.grid(row=5, column=0, padx=(20, 20), pady=(20, 0))
        self.appearance_mode_optionemenu = customtkinter.CTkOptionMenu(self.frame_left, values=["Light", "Dark", "System"],
                                                                       command=self.change_appearance_mode)
        self.appearance_mode_optionemenu.grid(row=6, column=0, padx=(20, 20), pady=(10, 20))

        # ============ frame_right ============

        self.frame_right.grid_rowconfigure(1, weight=1)
        self.frame_right.grid_rowconfigure(0, weight=0)
        self.frame_right.grid_columnconfigure(0, weight=1)
        self.frame_right.grid_columnconfigure(1, weight=0)
        self.frame_right.grid_columnconfigure(2, weight=1)

        self.map_widget = TkinterMapView(self.frame_right, corner_radius=0)
        self.map_widget.grid(row=1, rowspan=1, column=0, columnspan=3, sticky="nswe", padx=(0, 0), pady=(0, 0))

        self.entry = customtkinter.CTkEntry(master=self.frame_right,
                                            placeholder_text="type address")
        self.entry.grid(row=0, column=0, sticky="we", padx=(12, 0), pady=12)
        self.entry.bind("<Return>", self.search_event)

        self.button_5 = customtkinter.CTkButton(master=self.frame_right,
                                                text="Search",
                                                width=90,
                                                command=self.search_event)
        self.button_5.grid(row=0, column=1, sticky="w", padx=(12, 0), pady=12)

        # Set default values
        self.map_widget.set_address("Nashville, TN, USA")
        self.map_option_menu.set("OpenStreetMap")
        self.appearance_mode_optionemenu.set("Dark")

    def search_event(self, event=None):
        self.map_widget.set_address(self.entry.get())

    def set_marker_event(self):
        current_position = self.map_widget.get_position()
        self.marker_list.append(self.map_widget.set_marker(current_position[0], current_position[1]))

    def clear_marker_event(self):
        for marker in self.marker_list:
            marker.delete()

    def change_appearance_mode(self, new_appearance_mode: str):
        customtkinter.set_appearance_mode(new_appearance_mode)

    def change_map(self, new_map: str):
        if new_map == "OpenStreetMap":
            self.map_widget.set_tile_server("https://a.tile.openstreetmap.org/{z}/{x}/{y}.png")
        elif new_map == "Google normal":
            self.map_widget.set_tile_server("https://mt0.google.com/vt/lyrs=m&hl=en&x={x}&y={y}&z={z}&s=Ga", max_zoom=22)
        elif new_map == "Google satellite":
            self.map_widget.set_tile_server("https://mt0.google.com/vt/lyrs=s&hl=en&x={x}&y={y}&z={z}&s=Ga", max_zoom=22)
        elif new_map == "USTopo":
            self.map_widget.set_tile_server("https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer/tile/{z}/{y}/{x}", max_zoom=23)
        elif new_map == "USA Topo Map":
            self.map_widget.set_tile_server("https://services.arcgisonline.com/ArcGIS/rest/services/USA_Topo_Maps/MapServer/tile/{z}/{y}/{x}", max_zoom=15)
        elif new_map == "USGS Map Indices":
            self.map_widget.set_tile_server("https://index.nationalmap.gov/arcgis/rest/services/USTopoAvailability/MapServer/", max_zoom=23)

    def on_closing(self, event=0):
        self.destroy()

    def start(self):
        self.mainloop()


if __name__ == "__main__":
    app = App()
    app.start()