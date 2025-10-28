# Python version 3.X
from pyproj import CRS, Transformer
import json
import ssl
import urllib

def epsg_pyproj(crs_id):
    # Use pyproj to get information for a common WKID (e.g., WGS 84, WKID 4326)
    try:
        # Create a CRS object based on teh WKID/EPSG ID
        epsg_crs = CRS.from_user_input(crs_id)
        # Query the CRS object and return the JSON definition
        epsg_cs_json = epsg_crs.coordinate_system.to_json_dict()
        print(f"epsg_cs_json: {epsg_crs.coordinate_system.to_json()}")
        # Print some infor about the CRS
        print(f"Coord System info (pyproj):")
        print(f"EPSG          : {crs_id}")
        print(f"Name          : {epsg_crs.name}")
        print(f"Bounds (WSEN) : {epsg_crs.area_of_use.bounds}")
        # Get the axes info from the JSON definition
        print("Axis Info:")
        cs_orient = []
        cs_abbrev = []
        cs_units = []
        for item in epsg_cs_json["axis"]:
            cs_orient.append(str(item["direction"]))
            cs_abbrev.append(str(item["abbreviation"]))
            try:
                cs_units.append(str(item["unit"]["name"]))
            except TypeError:
                cs_units.append(str(item["unit"]))
        seen = set()
        cs_unit = [x for i, x in enumerate(cs_units) if x not in seen and not seen.add(x)]
        print(f"  Orientations  : {cs_orient}")
        print(f"  Abbreviations : {cs_abbrev}")
        print(f"  Unit          : {cs_unit}")

        # Return CRS name and units for use elsewhere
        return epsg_crs.name, cs_unit[0]

    except Exception as e:
        print(f"An error has occurred: {e.args[0]}")

def epsg_api(crs_id):
    # USING THE EPSG.ORG API TO RETURN PROJECTION INFO:
    # The URL from Swagger interface for looking up EPSG CRS IDs. See https://apps.epsg.org/api/swagger/ui/index
    crs_url = f"https://apps.epsg.org/api/v1/CoordRefSystem/{epsg_id}/"
    # print(crs_url)

    try:
        # SSL errors plagued the "requests" version of the code copied from the EPSG examples
        # Used the urllib (NOT urllib3) to manage the SSL connections and access the json data returned by the URL
        ssl_context = ssl.create_default_context()
        ssl_context.load_default_certs()
        try:
            print("\nInfo returned from EPSG API (CoordRefSystem):")
            # Use urllib to open the page
            # urllib.request returns a byte stream that must be captured immediately (it does not persist)
            # Query the EPSG database for coordinate reference system info (https://apps.epsg.org/api/v1/CoordRefSystem/{id}/)
            # Returns a JSON object describing the CRS and contains the API URLs to access additional information
            with urllib.request.urlopen(crs_url, context=ssl_context) as response:
                # Get the byte stream from the URL response
                json_crs_bytes = response.read()
                # Determine the encoding of the response
                encoding = response.headers.get_content_charset() or 'utf-8'
                # Convert the byte object to a string object
                json_crs_string = json_crs_bytes.decode(encoding)
                #print(f"json_crs_string: {json_crs_string}")
            # Load the json string into a json object
            jCrsData = json.loads(json_crs_string)
            #print(f"jCrsData JSON:\n {json.dumps(jCrsData, indent=4)}")
            # Print some info from the json object
            print(f"CRS Code : {str(jCrsData['Code'])}")
            print(f"Name     : {str(jCrsData['Name'])}")
            print(f"Remarks  : {str(jCrsData['Remark'])}")
            #print("Rev Date : {str(jCrsData['RevisionDate'])}")
            #print("CoordSys : {str(jCrsData['CoordSys']['Code'])}")
            # Retrieve the URL for the coordinate system definition used by the CRS
            cs_url = str(jCrsData["CoordSys"]["href"])
            #print(f"cs_url: {cs_url}")
            # Retrieve the URL for the extent definition used by the CRS
            for usage in jCrsData["Usage"]:
                extent_url = str(usage["Extent"]["href"])
                #print(f"extent_url: {extent_url}")

            # Now gather info from the Coordinate System and Extent API URLs
            print("\nInfo returned from EPSG API (CoordSystem and Extent):")
            # Query the EPSG database for Coordinate System info (https://apps.epsg.org/api/v1/CoordSystem/{id}/)
            with urllib.request.urlopen(cs_url, context=ssl_context) as response:
                # Get the byte stream from the URL response
                json_cs_bytes = response.read()
                # Determine the encoding of the response
                encoding = response.headers.get_content_charset() or 'utf-8'
                # Convert the byte object to a string object
                json_cs_string = json_cs_bytes.decode(encoding)
                #print(f"json_cs_string: {json_cs_string}")
            # Load the json string into a json object
            jCsData = json.loads(json_cs_string)
            #print(f"jCsData JSON:\n {json.dumps(jCsData, indent=4)}")
            # Extract some important info from the Axis component, including the units
            axis_orient = []
            axis_abbrev = []
            axis_units = []
            for item in jCsData["Axis"]:
                axis_orient.append(str(item["Orientation"]))
                axis_abbrev.append(str(item["Abbreviation"]))
                axis_units.append(str(item["Unit"]["Name"]))
            # Only return the unique unit definition (there should only be one)
            seen = set()
            axis_unit = [x for i, x in enumerate(axis_units) if x not in seen and not seen.add(x)]

            # Query the EPSG database for Extent info (https://apps.epsg.org/api/v1/Extent/{id}/)
            with urllib.request.urlopen(extent_url, context=ssl_context) as response:
                # Get the byte stream from the URL response
                json_ex_bytes = response.read()
                # Determine the encoding of the response
                encoding = response.headers.get_content_charset() or 'utf-8'
                # Convert the byte object to a string object
                json_ex_string = json_ex_bytes.decode(encoding)
                #print(f"json_ex_string: {json_ex_string}")
            # Load the json string into a json object
            jExData = json.loads(json_ex_string)
            #print(f"jExData JSON:\n {json.dumps(jExData, indent=4)}")
            # Extract the extents of the CS bounding box
            extent = (jExData["BoundingBoxWestBoundLongitude"], jExData["BoundingBoxSouthBoundLatitude"],
                      jExData["BoundingBoxEastBoundLongitude"], jExData["BoundingBoxNorthBoundLatitude"])

            # Print some info from the JSON object
            print(f"CS Code       : {str(jCsData['Code'])}")
            print(f"Name          : {str(jCsData['Name'])}")
            print(f"Remarks       : {str(jCsData['Remark'])}")
            print(f"Bounds (WSEN) : {str(extent)}")
            print("Axis Info:")
            print(f"  Orientations  : {axis_orient}")
            print(f"  Abbreviations : {axis_abbrev}")
            print(f"  Unit          : {axis_unit}")

            # Return some stuff to be used elsewhere:
            return str(jCrsData["Name"]), axis_unit[0]

        except urllib.error.HTTPError as e:
            print(f"HTTP Error: {e.code} - {e.reason}: The supplied EPSG ID is invalid.")
        except urllib.error.URLError as e:
            print(f"URL Error: {e.reason}")

    except Exception as e:
        print(e.args[0])


def coord_transform(in_id, out_id, map_x, map_y):
    # Transform coordinates from one EPSG to another using pyproj
    # Get CRS definition for NAD27 (WKID 4267)
    #nad27_crs = CRS("EPSG:4267")
    nad27_crs = CRS(f"EPSG:{in_id}")

    # Transform coordinates from NAD27 to TN State Plane (NAD27; feet)
    # Get CRS definition for TN State Plane (NAD27; feet) (WKID 2204)
    tnSpc27_crs = CRS("EPSG:2204")

    # Transform coordinates from NAD27 to TN State Plane (NAD27; feet)
    transformer = Transformer.from_crs(nad27_crs, tnSpc27_crs, always_xy=True)

    # Example coordinates (longitude, latitude)
    lon, lat = -83.9232, 35.9617  # Knoxville, TN

    # Transform
    x, y = transformer.transform(lon, lat)
    print("\nTransform coordinates example:")
    print(f"Original NAD 27 (degrees): ({lon}, {lat})")
    print(f"Transformed TN State Plane (NAD27; US feet): ({round(x,0)}, {round(y,0)})")


if __name__ == "__main__":
    # Get projection info based on WKID aka EPSG ID via pyproj or the epsg.org API

    # Common Tennessee WKIDs:
    # 2204: TN SPC NAD27 (US ft)
    # 2274: TN SPC NAD83 (US ft)
    # 3857: Web Mercator (WGS84)
    # 4267: NAD27
    # 4269: NAD83
    # 4326: WGS84
    # 32036: TN SPC NAD27 (US ft) [DEPRECATED; USE 2204. Deprecation of constituent map projection 11631 which was in error.]
    # 32136: TN SPC NAD83 (meters)

    # Supply a valid EPSG ID
    #epsg_id = "4326"
    epsg_id = input("Enter a valid WKID/EPSG ID (ex. 2204): ")

    name1, unit1 = epsg_pyproj(epsg_id)
    print(f"\n{name1}, {unit1}")
    name2, unit2 = epsg_api(epsg_id)
    print(f"\n{name2}, {unit2}")