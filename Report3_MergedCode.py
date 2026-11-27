"""
GEOM4009_WaterGroup.py

Downloads Planet imagery, mosaics WorldDEM Neo tiles, generates synthetic stream network
for given AOI

[MORE IN DEPTH SUMMARY]

Authors:
    spatulamcguillicuty
    
"""

import rasterio as rio
from rasterio.plot import show
from rasterio.merge import merge
import matplotlib.pyplot as plt
import glob
from osgeo import gdal
import whitebox_workflows as wbw

import asyncio
import json
import threading

from datetime import date, datetime, timedelta, timezone
from getpass import getpass
from pathlib import Path

from planet import Auth, Session, data_filter, order_request
from shapely.geometry import shape
from shapely.ops import unary_union

import os
import geopandas as gpd
from shapely.geometry import box
import argparse
import rasterio #need to change to rio as that is already imported
from rasterio.mask import mask

# DEM mosaicing and image orthorectification section
# Done by Samuel
def mosaic(filepath):
    """

    Parameters
    ----------
    filepath : The filepath of the DEMs.
    dems : All the DEMs in the file.
    Note that you should ensure all the files in the filepath are DEMs.

    Returns
    -------
    ouput_path: the output filepath.

    """
    dems = glob.glob(filepath)

    src_files_to_mosaic = []
    for file in dems:
        src = rio.open(file)
        src_files_to_mosaic.append(src)

    mosaic, output = merge(src_files_to_mosaic)

    out_meta = src_files_to_mosaic[0].meta.copy()
    out_meta.update(
        {
            "height": mosaic.shape[1],
            "width": mosaic.shape[2],
            "transform": output,
        }
    )

    fig, ax = plt.subplots(1, figsize=(12, 12))
    show(mosaic, cmap="terrain")
    plt.axis("off")
    plt.show()

    output_path = "merged_dem.tif"
    with rio.open(output_path, "w", **out_meta) as dest:
        dest.write(mosaic)

    for src in src_files_to_mosaic:
        src.close()

    return output_path


def orthoimage(dem_file, input_image, output_image):
    """

    Parameters
    ----------
    dem_file : The input DEM file.
    input_image : The input image file.
    output_image : The output image with DEM data.

    Returns
    -------
    output_image: The output image basecd on the dem file and the input image.

    """
    gdal.UseExceptions()

    warp_options = gdal.WarpOptions(
        format="GTiff",
        dstSRS="EPSG:4326",
        rpc=True,
        resampleAlg="bilinear",
        transformerOptions=[f"RPC_DEM={dem_file}", "RPC_DEM_MISSING_VALUE=0"],
    )

    ds = gdal.Warp(output_image, input_image, options=warp_options)
    ds = None

    return output_image


# Hydrological processing section
# Done by Stella
# does not return anything at the moment
def proc_dem(dem_name, wkdir):
    """
    Preprocesses the DEM so it can be read by Whitebox Workflows.

    Parameters
    ----------
    dem_name : str
        name of the DEM file including the .tif ending.
    wkdir : str
        Absolute path of the directory where the data being used is held.

    Returns
    -------
    None
    """


    # assigning working directory
    os.chdir(wkdir)

    # reading in dem, requires name of dem tif in working directory
    testing_dem_path = dem_name

    # first need to translate the .tif to a PREDICTOR algorithm that whitebox can read
    translate = gdal.TranslateOptions(
        format="GTiff",
        creationOptions=[
            "COMPRESS=LZW",
            "PREDICTOR=1",
        ],
    )
    
    #the input file should be changed to output_path from the mosaic function
    gdal.Translate(
        "WorldDEMNeo_DTM_015_N63_50_W135_50_DEM_fixed.tif",
        testing_dem_path,
        options=translate,
    )
    #warp put here for now, but should probably be moved to earlier function
    gdal.Warp(
        "WorldDEMNeo_DTM_015_N63_50_W135_50_DEM_proj.tif",
        "WorldDEMNeo_DTM_015_N63_50_W135_50_DEM_fixed.tif",
        dstSRS="EPSG:3578",
        resampleAlg="bilinear",
        )

# at the moment there is not a way to specify a minimum stream length
def stream_gen(dem_file, threshold):
    """
    Processes DEM to create stream network and other intermediate outputs.

    Parameters
    ----------
    dem_path : str
        Name of the fixed DEM file including the .tif ending
    threshold : int or float
        Flow accumulation threshold in number of cells.

    Returns
    -------
    None
    """


    # creating whitebox environment
    wbe = wbw.WbEnvironment()
    
    #creating whitebox toolbox env so I can use the olympic smoothing tool
    wbt = whitebox.WhiteboxTools()
    
    #wbt requires a working dir to put the outputs
    #later an input code should be put at the top of the script so it is not hardcoded
    wbt.set_working_dir(
        "C:\\Users\\tarly\\Documents\\University\\Fall_2026\\GEOM4009\\GroupProject\\whitebox_test"
    )

    # reading in raster to environment
    dem = wbe.read_raster(dem_file)
    
    # specifying no data value
    dem_nodata = wbe.conversion.raster_vector_conversion.set_nodata_value(
        input=dem, back_value=0, output="dem_nodata.tif"
    )
    
    #olympic smoothing filter to remove noise
    #the filter size is rather arbitrary at this point
    olympic = wbt.olympic_filter(
        i="dem_nodata.tif", filterx=5, filtery=5, output="olympic_dem.tif"
    )

    #reading in output to wbe environment
    olympic_dem = wbe.read_raster("olympic_dem.tif")
    
    
    #breached and then filled 
    #breach distance is currently the default shown in the whitbox documentation
    dem_breached = wbe.hydrology.depressions_storage.breach_depressions_least_cost(
        dem=olympic_dem,
        dist=50,
        fill_deps=True,
        output="breached.tif",
    )
    
    #reading in filled dem
    dem_filled = wbe.read_raster("breached.tif")


    # creating D8 flow direction
    wbe.hydrology.flow_routing.d8_pointer(dem=dem_filled, output="d8.tif")

    # read in flow direction
    d8_pntr = wbe.read_raster("d8.tif")

    # creating D8 flow accumulation
    wbe.hydrology.flow_routing.d8_flow_accum(
        input=d8_pntr, out_type="cells", output="flow_accum.tif", pntr=True
    )

    flow_accu = wbe.read_raster("flow_accum.tif")

    # The flow accumulation result has a lot of vertical lines, will have to look into
    # ways to optimize it later
    # could probably do a visualization segment so that the user could iteratively
    # decide what parameters are best

    # create stream network
    wbe.streams.network_extraction.extract_streams(
        input=flow_accu, threshold=threshold, output="stream_raster.tif"
    )

    streams = wbe.read_raster("stream_raster.tif")

    # calculating strahlers stream order
    wbe.streams.ordering_metrics.strahler_stream_order(
        d8_pntr=d8_pntr, streams=streams, output="strahler.tif"
    )

    strahler_streams = wbe.read_raster("strahler.tif")
    # result is poor because streams are very disjointed

    # convert to vector
    wbe.streams.network_extraction.raster_streams_to_vector(
        streams=strahler_streams, d8_pntr=d8_pntr, output="streams.gpkg"
    )
    # the client wants the flow accumulation raster, streams raster, and streams vector
    # layers


def main(wkdir, dem_file, input_image, output_image, threshold, aoi):
    main_planet(aoi)
    output_path = mosaic(wkdir)
    output_image = orthoimage(
        dem_file=dem_file, input_image=input_image, output_image=output_image
    )


# calling main function
if __name__ == "__main__":
    main()


"""
WheresMyWater - Planet Imagery Finder

Malcolm Smith Robson
Code developed based on Planet.com API tutorials, Reddit, and chatgpt


Public API (all synchronous, safe to call from Spyder/IPython):
    normalize_aoi
    search_scenes
    check_aoi_coverage
    ask_number
    ask_azimuth
    ask_date
    
Search PlanetScope imagery, check AOI coverage,
and optionally order a mosaic clipped to the AOI.
"""

import asyncio
import json
import threading

from datetime import date, datetime, timedelta, timezone
from getpass import getpass
from pathlib import Path

from planet import Auth, Session, data_filter, order_request
from shapely.geometry import shape
from shapely.ops import unary_union

ITEM_TYPE = "PSScene"


# ----------------------------------------------------------
# Helpers - Switched around the structure a bit (thanks reddit)
# ----------------------------------------------------------


def _run(coro):
    """Run asynchronous Planet code safely in Spyder."""

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    result = {}

    def worker():
        try:
            result["value"] = asyncio.run(coro)
        except Exception as error:
            result["error"] = error

    thread = threading.Thread(target=worker)
    thread.start()
    thread.join()

    if "error" in result:
        raise result["error"]

    return result["value"]


def normalize_aoi(aoi):
    """Accept a GeoJSON file or polygon."""

    if isinstance(aoi, (str, Path)):
        aoi = json.loads(Path(aoi).read_text())

    elif hasattr(aoi, "__geo_interface__"):
        aoi = aoi.__geo_interface__

    if aoi.get("type") == "FeatureCollection":
        if len(aoi["features"]) != 1:
            raise ValueError("AOI must contain one feature.")
        aoi = aoi["features"][0]

    if aoi.get("type") == "Feature":
        aoi = aoi["geometry"]

    if aoi.get("type") not in ("Polygon", "MultiPolygon"):
        raise ValueError("AOI must be a polygon.")

    if shape(aoi).is_empty or not shape(aoi).is_valid:
        raise ValueError("AOI polygon is invalid.")

    return aoi


# ----------------------------------------------------------
# Planet Searcher Function
# ----------------------------------------------------------


def search_scenes(
    aoi,
    start_date,
    end_date,
    max_cloud_cover=0.10,
    sun_azimuth_range=None,
    standard_quality_only=True,
    limit=100,
    api_key=None,
    max_view_angle=None,
    satellite_azimuth_range=None,
    min_sun_elevation=None,
):
    """
    Search for PlanetScope scenes.

    Cloud cover must be a fraction:
    0.05 = 5 percent.
    """

    start = datetime.combine(
        date.fromisoformat(start_date), datetime.min.time(), timezone.utc
    )

    end = datetime.combine(
        date.fromisoformat(end_date) + timedelta(days=1),
        datetime.min.time(),
        timezone.utc,
    )

    if end <= start:
        raise ValueError("End date must follow start date.")

    if not api_key:
        raise ValueError("Planet API key required.")

    filters = [
        data_filter.geometry_filter(normalize_aoi(aoi)),
        data_filter.date_range_filter("acquired", gte=start, lt=end),
        data_filter.range_filter("cloud_cover", lte=max_cloud_cover),
        data_filter.permission_filter(),
    ]

    # Additional filters selected by the user (these wont affect the download priority stuff)

    if standard_quality_only:
        filters.append(data_filter.std_quality_filter())

    if max_view_angle is not None:
        filters.append(data_filter.range_filter("view_angle", lte=max_view_angle))

    if sun_azimuth_range is not None:
        filters.append(
            data_filter.range_filter(
                "sun_azimuth", gte=sun_azimuth_range[0], lte=sun_azimuth_range[1]
            )
        )

    if satellite_azimuth_range is not None:
        filters.append(
            data_filter.range_filter(
                "satellite_azimuth",
                gte=satellite_azimuth_range[0],
                lte=satellite_azimuth_range[1],
            )
        )

    if min_sun_elevation is not None:
        filters.append(data_filter.range_filter("sun_elevation", gte=min_sun_elevation))

    async def search():

        async with Session(auth=Auth.from_key(api_key)) as session:

            client = session.client("data")

            return [
                scene
                async for scene in client.search(
                    [ITEM_TYPE], data_filter.and_filter(filters), limit=limit
                )
            ]

    return _run(search())


# ----------------------------------------------------------
# AOI Coverage Function
# ----------------------------------------------------------


def check_aoi_coverage(aoi, scenes):
    """
    Calculate approximate AOI footprint coverage.

    This is not the percentage of cloud-free imagery.
    """

    if not scenes:
        return 0.0

    polygon = shape(normalize_aoi(aoi))

    footprints = unary_union([shape(scene["geometry"]) for scene in scenes])

    return polygon.intersection(footprints).area / polygon.area


# ----------------------------------------------------------
# Order Function - Composite and Clip
# ----------------------------------------------------------


def order_composite(
    aoi, scenes, out_dir, product_bundle="analytic_sr_udm2", dry_run=True, api_key=None
):
    """Preview or download a clipped Planet mosaic."""

    if not scenes:
        raise ValueError("No scenes selected.")

    # Put lower-cloud scenes last in the mosaic.
    scenes = sorted(
        scenes, key=lambda x: x["properties"].get("cloud_cover", 1), reverse=True
    )

    request = order_request.build_request(
        name="WheresMyWater_composite",
        products=[
            order_request.product(
                [scene["id"] for scene in scenes], product_bundle, ITEM_TYPE
            )
        ],
        tools=[
            order_request.composite_tool(),
            order_request.clip_tool(normalize_aoi(aoi)),
        ],
    )

    # Preview the order without downloading

    if dry_run:
        print("\nORDER PREVIEW - no download or quota used:")
        print(json.dumps(request, indent=2))
        return None

    Path(out_dir).mkdir(parents=True, exist_ok=True)

    async def download():

        async with Session(auth=Auth.from_key(api_key)) as session:

            client = session.client("orders")

            order = await client.create_order(request)

            print("Order ID:", order["id"])

            await client.wait(order["id"])

            return await client.download_order(order["id"], directory=Path(out_dir))

    return _run(download())


# ----------------------------------------------------------
# User Input Functions
# ----------------------------------------------------------


def ask_number(question, default=None, minimum=0, maximum=100):
    """Ask for a number and check that it is valid."""

    while True:
        answer = input(question).strip()

        if answer == "":
            return default

        try:
            number = float(answer)

            if minimum <= number <= maximum:
                return number

        except ValueError:
            pass

        print(f"Enter a number from {minimum} to {maximum}.")


def ask_azimuth(question):
    """Ask for an azimuth range such as 120,200."""

    while True:
        answer = input(question).strip()

        if answer == "":
            return None

        try:
            low, high = [float(x) for x in answer.split(",")]

            if 0 <= low <= high <= 360:
                return low, high

        except ValueError:
            pass

        print("Format: minimum,maximum (e.g. 120,200).")


def ask_date(question):
    """Ask for a date formatted YYYY-MM-DD."""

    while True:
        answer = input(question).strip()

        try:
            if date.fromisoformat(answer).isoformat() == answer:
                return answer

        except ValueError:
            pass

        print("Format: YYYY-MM-DD (e.g. 2025-08-15).")


# ----------------------------------------------------------
# Main Program - Actual interactable tool
# ----------------------------------------------------------


def main_planet(aoi=None):
    """Run Planet imagery search with user-selected filters."""

    print("\n=== WheresMyWater: Planet Imagery Finder ===")
    print("Press Enter to accept defaults or skip optional filters.\n")

    # API key

    api_key = getpass("Planet API key (hidden input): ").strip()

    if not api_key:
        print("A Planet API key is required.")
        return

    # AOI - temporary until Charles's AOI is integrated

    if aoi is None:

        sample_aoi = {
            "type": "Polygon",
            "coordinates": [
                [
                    [-75.75, 45.35],
                    [-75.60, 45.35],
                    [-75.60, 45.45],
                    [-75.75, 45.45],
                    [-75.75, 45.35],
                ]
            ],
        }

        print("AOI must use WGS84 longitude/latitude (EPSG:4326).")

        path = (
            input(
                "AOI GeoJSON path (e.g. E:\\GIS\\aoi.geojson); "
                "Enter = sample Ottawa AOI: "
            )
            .strip()
            .strip('"')
        )

        aoi = path if path else sample_aoi

    aoi = normalize_aoi(aoi)

    # ------------------------------------------------------
    # User chooses all the imagery filters
    # ------------------------------------------------------

    print("\n--- Choose Planet imagery filters ---")

    start = ask_date("Start date (YYYY-MM-DD, e.g. 2025-08-15): ")

    end = ask_date("End date (YYYY-MM-DD, e.g. 2025-08-30): ")

    while end < start:
        print("End date must not be before start date.")
        end = ask_date("End date (YYYY-MM-DD, e.g. 2025-08-30): ")

    cloud = ask_number("Maximum cloud cover % (e.g. 5 means 5%) [10]: ", 10)

    view = ask_number(
        "Maximum view angle degrees (e.g. 15; Enter = no limit): ", None, 0, 90
    )

    sun_az = ask_azimuth("Sun azimuth min,max degrees (e.g. 120,200; Enter = skip): ")

    sat_az = ask_azimuth(
        "Satellite azimuth min,max degrees (e.g. 100,250; Enter = skip): "
    )

    sun_elev = ask_number(
        "Minimum sun elevation degrees (e.g. 25; Enter = skip): ", None, -90, 90
    )

    quality = input("Standard-quality images only? (yes/no) [yes]: ").strip().lower()

    while quality not in ("", "yes", "no", "y", "n"):
        quality = input("Enter yes or no [yes]: ").strip().lower()

    min_cover = ask_number("Minimum AOI covered by EACH scene % [0]: ", 0)

    limit = int(
        ask_number("Max search results (whole number, e.g. 100) [100]: ", 100, 1, 10000)
    )

    count = int(
        ask_number("Max scenes to order (whole number, e.g. 10) [10]: ", 10, 1, 1000)
    )

    print("\nBundle options:")
    print("1 = 4-band surface reflectance")
    print("2 = 8-band surface reflectance")

    bundle_choice = input("Choose 1 or 2 [1]: ").strip()

    while bundle_choice not in ("", "1", "2"):
        bundle_choice = input("Enter 1 or 2 [1]: ").strip()

    if bundle_choice == "2":
        bundle = "analytic_8b_sr_udm2"
    else:
        bundle = "analytic_sr_udm2"

    output = input(
        "Output folder (e.g. E:\\GIS\\planet_output) " "[planet_output]: "
    ).strip()

    if output == "":
        output = "planet_output"

    # ------------------------------------------------------
    # Search Planet API for real
    # ------------------------------------------------------

    print("\nSearching Planet...")
    print("Searching does NOT order imagery.")

    try:
        scenes = search_scenes(
            aoi=aoi,
            start_date=start,
            end_date=end,
            max_cloud_cover=cloud / 100,
            sun_azimuth_range=sun_az,
            standard_quality_only=quality not in ("no", "n"),
            limit=limit,
            api_key=api_key,
            max_view_angle=view,
            satellite_azimuth_range=sat_az,
            min_sun_elevation=sun_elev,
        )

    except Exception as error:
        print("Search failed:", error)
        print("Check your API key, filters and Planet permissions.")
        return

    print("Scenes found:", len(scenes))

    if not scenes:
        return

    # ------------------------------------------------------
    # Check image coverage
    # ------------------------------------------------------

    polygon = shape(aoi)

    suitable = [
        scene
        for scene in scenes
        if (polygon.intersection(shape(scene["geometry"])).area / polygon.area * 100)
        >= min_cover
    ]

    # Select scenes with the lowest cloud cover first

    suitable.sort(key=lambda x: x["properties"].get("cloud_cover", 1))

    selected = suitable[:count]

    print("Selected scenes:", len(selected))

    for scene in selected:

        cloud_value = scene["properties"].get("cloud_cover")

        if cloud_value is not None:
            cloud_text = f"{cloud_value * 100:.1f}%"
        else:
            cloud_text = "unknown"

        print(
            scene["id"], "|", scene["properties"].get("acquired"), "| cloud", cloud_text
        )

    if not selected:
        print("No scenes meet the minimum AOI coverage.")
        return

    coverage = check_aoi_coverage(aoi, selected)

    print(f"\nApproximate AOI footprint coverage: {coverage:.1%}")
    print("Footprint coverage does not mean cloud-free coverage.")

    # ------------------------------------------------------
    # Preview your order
    # ------------------------------------------------------

    order_composite(aoi, selected, output, bundle, dry_run=True, api_key=api_key)

    # ------------------------------------------------------
    # Double check before downloading
    # ------------------------------------------------------

    print("\nReal Planet orders may use quota or incur charges.")

    confirm = input("Type ORDER to download; Enter to stop: ").strip()

    if confirm != "ORDER":
        print("Stopped. No order submitted.")
        return

    try:
        files = order_composite(
            aoi, selected, output, bundle, dry_run=False, api_key=api_key
        )

        print("Downloaded:", files)

    except Exception as error:
        print("Order/download failed:", error)
        print("Check your Planet account before retrying.")


# ----------------------------------------------------------
# Runnith thy program
# ----------------------------------------------------------

if __name__ == "__main__":
    main()


# main funtion of the whole script
# does not work yet as all of the script has not ben merged
def main(wkdir, dem_file, input_image, output_image, threshold, aoi):
    main_planet(aoi)
    output_path = mosaic(wkdir)
    output_image = orthoimage(
        dem_file=dem_file, input_image=input_image, output_image=output_image
    )


# calling main function
if __name__ == "__main__":
    main()






@author: charlespianosi

import os
import geopandas as gpd
from shapely.geometry import box
import argparse
import rasterio
from rasterio.merge import merge
from rasterio.mask import mask


def find_watershed_files(directory):
    """
   Identify and retrieve GeoPackage files from a specified directory.

    Searches the input directory for ".gpkg" files
    and creates a dictionary containing watershed names and
    their corresponding file paths.

    Parameters
    ----------
    directory : str
    Path to the directory containing watershed GeoPackage files.

    Returns
    -------
    Dictionary where keys are watershed names,
    and values are their corresponding file paths.
    """
    

    watersheds = {}

    for filename in os.listdir(directory):

        if filename.endswith(".gpkg"):

            filepath = os.path.join(directory, filename)

            name = os.path.splitext(filename)[0]

            watersheds[name] = filepath

    if not watersheds:
        print("No geopackage files")

    return watersheds


def aoi_selector(xmin, ymin, xmax, ymax, crs="EPSG:3579"):
    """
    SUMMARY.

    Parameters
    ----------
    xmin : Int or float
        The minimum x-coordinate of the bounding box
    ymin : Int or float
        The minimum y-coordinate of the bounding box
    xmax : Int or float
        The maximum x-coordinate of the bounding box
    ymax : Int or float
        The maximum y-coordinate of the bounding box
    crs : String, optional
        The projection desired. The default is "EPSG:3579".

    Returns
    -------
    A defined bounding box
    """
    bounding_box = box(xmin, ymin, xmax, ymax)

    aoi = gpd.GeoDataFrame({"id": [1]}, geometry=[bounding_box], crs=crs)

    return aoi


def shedfinder(aoi, watersheds):
    """
    Finds watersheds that intersect the chosen AOI

    Function reads and transforms the gpkg files and then selects watersheds
    that intersect with the AOI.

    Parameters
    ----------
    aoi : geopandas.GeoDataFrame
    GeoDataFrame containing the user-defined AOI.
    watersheds : dict
    Dictionary containing watershed names as keys and their
    corresponding GeoPackage file paths as values.

    Returns
    -------
    intersections
    Dictionary containing the selected watershed features.
    Keys represent watershed names, and values are GeoDataFrames
    containing the intersecting features.

    Raises
    ------
    ValueError
    If the AOI or watershed gpkg file is not projected
    """

    intersections = {}

    if aoi.crs is None:
        raise ValueError("AOI CRS is missing.")

    for name, filepath in watersheds.items():

        watershed = gpd.read_file(filepath)

        if watershed.crs is None:
            raise ValueError(f"Watershed CRS is missing: {name}")

        aoi_projected = aoi.to_crs(watershed.crs)

        selection = watershed[
            watershed.intersects(aoi_projected.geometry.iloc[0])
        ].copy()

        intersections[name] = selection

        print(f"{name}: {len(selection)} intersecting features")

    return intersections


def watershedfiler(intersections, desired_output_directory):
    """
    Save selected watershed features as individual GeoPackage files.

    Iterate through the watershed intersection results list
    and export each GeoDataFrame to the specified
    directory. Output files are saved using the original watershed
    name, followed by the suffix "_selected".

    Parameters
    ----------
    intersections : dict
    Dictionary containing watershed names as keys and GeoDataFrames
    of intersecting watershed features as values.
    desired_output_directory : str
    Path to the directory where the selected watershed files
    will be saved.

    Returns
    -------
    None
    """
    os.makedirs(desired_output_directory, exist_ok=True)

    for name, watershed in intersections.items():

        if watershed.empty:
            print(f"Skipping {name}: no intersecting features.")
            continue

        output_file = os.path.join(
            desired_output_directory, f"{name}_selected.gpkg"
        )

        watershed.to_file(output_file, driver="GPKG")

        print(f"Saved: {output_file}")


def find_dem_files(directory):
    """
    Find and pull DEM rasters from a specified directory.

    The function searches the input directory for Digital Elevation
    Model (DEM) files with .tif or .tiff extensions and creates a
    dictionary containing raster names and their corresponding
    file paths.

    Parameters
    ----------
    directory : str
    Path to the directory containing rasters.

    Returns
    -------
    dict
    Dictionary where keys are DEM filenames
    and values are their corresponding file paths.

    Raises
    ------
    FileNotFoundError
    If no GeoTIFF files are found in the directory.
    """

    dem_files = {}

    for filename in os.listdir(directory):

        if filename.lower().endswith((".tif", ".tiff")):

            filepath = os.path.join(directory, filename)

            name = os.path.splitext(filename)[0]

            dem_files[name] = filepath

    if not dem_files:
        raise FileNotFoundError("No DEM files found.")

    return dem_files


def demselector(aoi, dem_files):
    """
    Locate DEM tiles which intersect the AOI.

    The function itreates through each DEM raster, transforms the AOI into
    the raster's coordinate reference system, and compares the AOI
    geometry with the raster's boundary.

    Parameters
    ----------
    aoi : geopandas.GeoDataFrame
    GeoDataFrame containing the user-defined Area of Interest.
    dem_files : dict
    Dictionary containing DEM names as keys and their corresponding
    raster file paths as values.

    Returns
    -------
    dict
    Dictionary containing the DEM tiles that intersect the AOI.
    Keys represent DEM names, and values are their corresponding
    raster file paths.

    Raises
    ------
    ValueError
    When AOI is not projected
    Notes
    -----
    The AOI is reprojected to match the CRS of each DEM before
    checking for intersection.
    """

    intersecting_dems = {}

    if aoi.crs is None:
        raise ValueError("AOI CRS is missing.")

    for name, filepath in dem_files.items():

        with rasterio.open(filepath) as dem:

            aoi_projected = aoi.to_crs(dem.crs)

            dem_bounds = box(*dem.bounds)

            if aoi_projected.geometry.iloc[0].intersects(dem_bounds):

                intersecting_dems[name] = filepath

                print(f"{name}: Intersects with chosen AOI")

            else:

                print(f"{name}: Does not intersect with chosen AOI")

    return intersecting_dems


def dem_mosaicker(intersecting_dems, output_directory):
    """
    Combine intersecting DEM tiles into a single raster mosaic.

    The function opens the selected DEM rasters and combines them into a 
    single mosaic using Rasterio's merge function.

    The resulting mosaic is saved as a GeoTIFF file named
    "dem_mosaic.tif" in the output directory.

    Parameters
    ----------
    intersecting_dems : dict
    Dictionary containing DEM names as keys and their corresponding
    raster file paths as values.
    output_directory : str
    Path to the directory where the mosaicked DEM will be saved.
    The directory is created if it does not exist.

    Returns
    -------
    str
    File path to the generated DEM mosaic.

    Raises
    ------
    ValueError
    If no DEM tiles are provided.
    ValueError
    If the input DEM tiles have different coordinate references
    systems.
    ValueError
    If the input DEM tiles have different spatial resolutions.
    """

    if not intersecting_dems:
        raise ValueError("No DEM tiles available for mosaicking.")

    os.makedirs(output_directory, exist_ok=True)

    dem_datasets = []

    try:
        for name, filepath in intersecting_dems.items():

            dem = rasterio.open(filepath)

            dem_datasets.append(dem)

        reference = dem_datasets[0]

        for dem in dem_datasets[1:]:

            if dem.crs != reference.crs:
                raise ValueError("DEM tiles have different CRS.")

            if dem.res != reference.res:
                raise ValueError("DEM tiles have different resolutions.")

        mosaic, output_transform = merge(dem_datasets)

        output_metadata = reference.meta.copy()

        output_metadata.update(
            {
                "driver": "GTiff",
                "height": mosaic.shape[1],
                "width": mosaic.shape[2],
                "transform": output_transform,
            }
        )

        output_file = os.path.join(output_directory, "dem_mosaic.tif")

        with rasterio.open(output_file, "w", **output_metadata) as dest:

            dest.write(mosaic)

        print(f"DEM mosaic saved: {output_file}")

    finally:
        for dem in dem_datasets:
            dem.close()

    return output_file


def aoi_buffer_zone(aoi, buffer_distance):
    """
    Generate a buffer around the user-defined AOI.
    This function is optional and will default to zero.
    Reprojects the AOI to EPSG:3579 (Yukon Albers),
    applies the specified buffer distance to its geometry, and
    returns the resulting buffered polygon as a GeoDataFrame.

    Parameters
    ----------
    aoi : geopandas.GeoDataFrame
    GeoDataFrame defining the original AOI.
    buffer_distance : int or float
    Distance, in metres, by which the AOI geometry is to be buffered.

    Returns
    -------
    geopandas.GeoDataFrame
    GeoDataFrame containing the buffered AOI polygon projected as Yukon Albers.
    """

    aoi_projected = aoi.to_crs("EPSG:3579")

    buffers = aoi_projected.geometry.buffer(buffer_distance)

    buffered_aoi = gpd.GeoDataFrame(
        {"id": [1]}, geometry=buffers, crs=aoi_projected.crs
    )

    return buffered_aoi


def dem_clipper(mosaic_file, buffered_aoi, output_directory):
    """
    Clip a DEM mosaic to the extent of the AOI

    Reprojects the buffered AOI to match the DEM's
    coordinate system and uses mask function
    to extract only the pixels in the AOI. The resulting clipped raster 
    is saved as a GeoTIFF file named "dem_clipped.tif" in output directory.

    Parameters
    ----------
    mosaic_file : str
    File path to the input DEM mosaic.
    buffered_aoi : geopandas.GeoDataFrame
    GeoDataFrame containing the buffered AOI polygon.
    output_directory : str
    Path to the directory where the clipped DEM will be saved.

    Returns
    -------
    str
    The file path to the generated clipped DEM raster.
    """

    os.makedirs(output_directory, exist_ok=True)

    with rasterio.open(mosaic_file) as dem:

        aoi_projected = buffered_aoi.to_crs(dem.crs)

        geometries = [
            geometry.__geo_interface__ for geometry in aoi_projected.geometry
        ]

        clipped_dem, clipped_transform = mask(dem, geometries, crop=True)

        output_metadata = dem.meta.copy()

        output_metadata.update(
            {
                "driver": "GTiff",
                "height": clipped_dem.shape[1],
                "width": clipped_dem.shape[2],
                "transform": clipped_transform,
            }
        )

        output_file = os.path.join(output_directory, "dem_clipped.tif")

        with rasterio.open(output_file, "w", **output_metadata) as dest:

            dest.write(clipped_dem)

    print(f"Clipped DEM saved: {output_file}")

    return output_file


def main():

    parser = argparse.ArgumentParser(
        description="Select watersheds intersecting user-defined AOI."
    )

    parser.add_argument(
        "--watershed-dir",
        required=True,
        help="Directory containing watershed GeoPackages.",
    )

    parser.add_argument("--xmin", type=float, required=True)
    parser.add_argument("--ymin", type=float, required=True)
    parser.add_argument("--xmax", type=float, required=True)
    parser.add_argument("--ymax", type=float, required=True)

    parser.add_argument(
        "--crs",
        default="EPSG:3579",
        help="AOI coordinate reference system. Default is Yukon Albers, EPSG:3579",
    )

    parser.add_argument(
        "--output-dir",
        required=True,
        help="Directory in which to save output files.",
    )

    parser.add_argument(
        "--dem-dir",
        required=True,
        help="Directory containing DEM GeoTIFF tiles.",
    )

    parser.add_argument(
        "--buffer",
        type=float,
        default=0,
        help="Buffer distance around AOI in metres. Default is 0.",
    )

    args = parser.parse_args()

    watersheds = find_watershed_files(args.watershed_dir)

    aoi = aoi_selector(args.xmin, args.ymin, args.xmax, args.ymax, args.crs)

    intersections = shedfinder(aoi, watersheds)

    watershedfiler(intersections, args.output_dir)

    dem_files = find_dem_files(args.dem_dir)

    buffered_aoi = aoi_buffer_zone(aoi, args.buffer)

    print(f"Found {len(dem_files)} DEM tiles.")

    intersecting_dems = demselector(buffered_aoi, dem_files)

    print(f"\nSelected {len(intersecting_dems)} DEM tiles.")

    mosaic_file = dem_mosaicker(intersecting_dems, args.output_dir)

    clipped_dem = dem_clipper(mosaic_file, buffered_aoi, args.output_dir)


def getconfig(cfg_path):
    """
    Open config file and read contents.


    Parameters
    ----------
    cfg_path : str
        path to config file

    Returns
    -------
    config: tuple
        user, contestants, logfile, level, uppercase

    """
    cfg = os.path.expanduser(cfg_path)
    config = RawConfigParser()  # run the parser

    try:
        config.read(cfg)  # read file
        # now get the variables stored in the config file
        # there are 3 categories - names, logging, and settings [EDIT]

        user = config.get("Names", "user")
        contestants = config.get("Names", "contestants")
        logfile = config.get("Logging", "logfile")
        level = config.get("Logging", "level")
        uppercase = config.get("Settings", "uppercase")
        if uppercase.lower() == "true":
            uppercase = True
        else:
            uppercase = False
    except:
        print("Trouble reading config file, please check the file and path are valid\n")
        sys.exit(1)

    return (user, contestants, logfile, level, uppercase)




if __name__ == "__main__":
    main()