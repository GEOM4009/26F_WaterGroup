# -*- coding: utf-8 -*-
"""
Report4_WorkingCode.py

WhereIsMyWater

Takes AOI in the Yukon, mosaics provided DEMs in AOI, downloads Planet imagery,
orthorectifies imagery, generates synthetic stream network, downloads outputs

When run at the command line the config file must be pointed to as a required input

Created on Fri Nov 27 13:17:52 2026

@authors: Malcolm Smith Robson, Stella McTaggart, Charles Pianosi, Samuel Galazka

Version 2
"""

import asyncio
import json
import threading

from datetime import date, datetime, timedelta, timezone
from getpass import getpass
from pathlib import Path

from planet import Auth, Session, data_filter, order_request, reporting
import geopandas as gpd
from shapely.geometry import shape, mapping, box
from shapely.ops import unary_union

import whitebox_workflows as wbw
from osgeo import gdal
import os

import whitebox
import sys
from configparser import RawConfigParser
import argparse

import rasterio as rio
from rasterio import merge, mask
import glob

# %% Samuel
# -----------------------------------------------------------
# DEM Functions (Samuel)
# -----------------------------------------------------------


project_folder = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
dem_folder = os.path.join(project_folder, "DEM Tiles")
polygon_folder = os.path.join(project_folder, "Polygons")
output_folder = os.path.join(project_folder, "Outputs")
input_image = os.path.join(project_folder, "composite.tif")


def mosaic(filepath, output_folder):
    """
    Mosaics DEM tiles in a specified folder

    Parameters
    ----------
    filepath : The filepath of the DEMs.
    output_folder: The output folder of the mosaicked DEM
    Note that you should ensure all the files in the filepath are DEMs.

    Author: Samuel

    Returns
    -------
    ouput_path: the output filepath.

    """
    from rasterio.merge import merge
    from rasterio.mask import mask

    dems = glob.glob(os.path.join(filepath, "*.tif"))

    if not dems:
        raise FileNotFoundError("No DEM files found.")

    os.makedirs(output_folder, exist_ok=True)

    try:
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
                "nodata": -32767,
            }
        )

        output_path = os.path.join(output_folder, "merged_dem.tif")
        with rio.open(output_path, "w", **out_meta) as dest:
            dest.write(mosaic)
    finally:
        for src in src_files_to_mosaic:
            src.close()

    print("Saved:", output_path)
    print("Exists:", os.path.exists(output_path))

    return output_path


def clip_image(file, aoi, output_folder):
    """
    Clips downloaded image to the AOI

    Author: Samuel

    Parameters
    ----------
    file : The DEM File.
    aoi : The aoi based on a bounding box or geometry.

    Returns
    -------
    out_image: The clipped output image

    """
    from rasterio.merge import merge
    from rasterio.mask import mask

    if isinstance(aoi, gpd.GeoDataFrame):
        boundary = aoi.copy()
    else:
        boundary = gpd.read_file(aoi)

    if boundary.empty:
        raise ValueError("The AOI contains no geometries.")

    with rio.open(file) as src:
        if boundary.crs != src.crs:
            boundary = boundary.to_crs(src.crs)
        out_image, out_transform = mask(
            src, boundary.geometry, crop=True, nodata=-32767
        )
        out_meta = src.meta.copy()

    out_meta.update(
        {
            "driver": "GTiff",
            "height": out_image.shape[1],
            "width": out_image.shape[2],
            "transform": out_transform,
            "nodata": -32767,
        }
    )

    os.makedirs(output_folder, exist_ok=True)

    output_path = os.path.join(output_folder, "clipped_dem.tif")
    with rio.open(output_path, "w", **out_meta) as dest:
        dest.write(out_image)

    print(f"File saved to: {output_path}")

    return output_path


def orthoimage(dem_file, input_image, output_image):
    """
    Orthorectifies clipped image using mosaiced DEM

    Author: Samuel

    Parameters
    ----------
    dem_file : The input DEM file.
    input_image : The input image file.
    output_image : The output image with DEM data.

    Returns
    -------
    output_image: The output image based on the dem file and the input image.

    """
    gdal.UseExceptions()

    warp_options = gdal.WarpOptions(
        format="GTiff", dstSRS="EPSG:4326", resampleAlg="bilinear"
    )

    ds = gdal.Warp(output_image, input_image, options=warp_options)
    if ds is None:
        raise RuntimeError("GDAL failed to create the output image.")
    ds = None

    print(f"Orthorectified image saved to: {output_image}")

    return output_image


# %% Malcolm
"""
Planet Imagery Finder

Malcolm Smith Robson

Search PlanetScope imagery, check AOI coverage,
and optionally order a mosaic harmonized clipped to the AOI.

Development attribution: the original code credits Planet API tutorials,
Reddit and ChatGPT. The official references in the report document techniques I
used in this section.
Documentation and citation review assisted by OpenAI ChatGPT.

References (references for the entire code are available in our report)

[1] Planet, Async SDK User Guide.
    https://planet-sdk-for-python.readthedocs.io/en/stable/python/async-sdk-guide/
[2] Planet, Python SDK API Reference.
    https://planet-sdk-for-python.readthedocs.io/en/stable/python/sdk-reference/
[3] Python Software Foundation, asyncio Runners.
    https://docs.python.org/3/library/asyncio-runner.html
[4] Python Software Foundation, Event Loop.
    https://docs.python.org/3/library/asyncio-eventloop.html
[5] Python Software Foundation, threading.
    https://docs.python.org/3/library/threading.html
[6] GeoPandas, GeoDataFrame.to_crs.
    https://docs.geopandas.org/en/stable/docs/reference/api/geopandas.GeoDataFrame.to_crs.html
[7] Shapely, User Manual (geometry operations and GeoJSON mappings).
    https://shapely.readthedocs.io/en/latest/manual.html
[8] Planet, Orders API Tools (harmonize, clip and composite).
    https://docs.planet.com/develop/apis/orders/tools/
[9] Python Software Foundation, configparser.
    https://docs.python.org/3/library/configparser.html
[10] Python Software Foundation, Expressions (comprehensions and lambda).
     https://docs.python.org/3/reference/expressions.html
     
"""

ITEM_TYPE = "PSScene"

# ----------------------------------------------------------
# Helpers - Switched around the structure a bit (thanks reddit)
# ----------------------------------------------------------


def _run(coro):
    """
    Run asynchronous Planet code safely in Spyder.
    
    Use a separate thread when an event loop is already running, as can
    occur in Spyder or IPython. Wait for the coroutine to finish before
    returning its result to the calling function.
    
    
    Parameters
    ----------
    coro : collections.abc.Coroutine
        Coroutine created by calling an asynchronous function.

    Returns
    -------
    object
        Result returned by the coroutine.

    Raises
    ------
    Exception
        Any exception raised during execution of the coroutine.
        
    Note
    ----
    This is a blocking wrapper, not a background download. My original
    code credits Reddit for the structure yet upon further research the
    origional credit is to the actual Planet, Async SDK User Guide [3],[4].

    Author: Malcolm
    """

    # since async.run cannot start a second event loop in the same thread
    # this checks whether spyder already has one running 

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    # the nested worker will access coro and the result from _run and then
    # the dictionary passes the result to the caller
    result = {}

    def worker():
        """
        Execute the coroutine in the worker thread.

        Store its result or exception in the enclosing function's dictionary.

        Returns
        -------
        None
            Results are communicated through the shared result dictionary.
        """
        try:
            result["value"] = asyncio.run(coro)
        except Exception as error:
            result["error"] = error

    
    thread = threading.Thread(target=worker)
    thread.start()
    thread.join() # this blocks the caller until the worker finishes (Planet states
    # that this does not run in the background)

    if "error" in result:
        raise result["error"]

    return result["value"]


# ---------------------------------------------------------
# AOI reformatter
# ---------------------------------------------------------
def normalize_aoi(aoi):
    """
    Convert Charles's GeoDataFrame into a GeoJSON polygon.

    Also accepts a GeoJSON file or an existing polygon.
    Planet requires coordinates in EPSG:4326.

    Author: Malcolm
    """

    # I changed this a bunch to accept chuck's aoi
    if isinstance(aoi, gpd.GeoDataFrame):

        if aoi.empty:
            raise ValueError("The AOI GeoDataFrame is empty.")

        if aoi.crs is None:
            raise ValueError("The AOI has no defined CRS.")

        # Convert to WGS84 for the Planet API
        aoi = aoi.to_crs(epsg=4326)

        # Combine all geometries into one AOI
        polygon = unary_union(aoi.geometry.dropna())

        aoi = mapping(polygon)

    # Check polygon type
    if aoi.get("type") not in ("Polygon", "MultiPolygon"):
        raise ValueError("AOI must be a polygon.")

    # Check polygon validity
    if shape(aoi).is_empty or not shape(aoi).is_valid:
        raise ValueError("AOI polygon is invalid.")

    return aoi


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
    Search the Planet Data API for PlanetScope Imagery.

    Combine the AOI, acquisition dates, cloud cover and permissions with
    any optional imagery filters before retrieving matching scenes.
    
    Parameters
    ----------
    aoi : geopandas.GeoDataFrame or dict
        Area of interest accepted by normalize_aoi.
    start_date : str
        First acquisition date in YYYY-MM-DD format, inclusive (UTC).
    end_date : str
        Last acquisition date in YYYY-MM-DD format, inclusive (UTC).
    max_cloud_cover : float, optional
        Maximum cloud cover as a fraction from 0 to 1. Default is 0.10.
    sun_azimuth_range : tuple of float or None, optional
        Minimum and maximum sun azimuth in degrees; None omits the filter.
    standard_quality_only : bool, optional
        Restrict the search to standard-quality imagery. Default is True.
    limit : int, optional
        Maximum number of search results. Default is 100.
    api_key : str or None, optional
        Planet API key. A non-empty key is required.
    max_view_angle : float or None, optional
        Maximum viewing angle in degrees; None omits the filter.
    satellite_azimuth_range : tuple of float or None, optional
        Minimum and maximum satellite azimuth in degrees.
    min_sun_elevation : float or None, optional
        Minimum sun elevation in degrees; None omits the filter.

    Returns
    -------
    list of dict
        Planet scene records matching the filters, up to the search limit.
        
    Raises
    ------
    ValueError
        If dates are invalid or reversed, the API key is missing, or the
        AOI fails validation.
    
    Notes
    -----
    API authentication and request errors are passed to the caller.
    The asynchronous search pattern is documented in references [1], [2]

    Author: Malcolm
    """

    
    start = datetime.combine(
        date.fromisoformat(start_date), datetime.min.time(), timezone.utc #converts start date to midnight
    )

    end = datetime.combine(
        date.fromisoformat(end_date) + timedelta(days=1), # adds a day so the entire end date is included in search
        datetime.min.time(),
        timezone.utc,
    )

    if end <= start:
        raise ValueError("End date must follow start date.")

    if not api_key:
        raise ValueError("Planet API key required.")

    filters = [ # builds the required search filters using Planet SDK [1],[2]
        data_filter.geometry_filter(normalize_aoi(aoi)),
        data_filter.date_range_filter("acquired", gte=start, lt=end), # gte includes the start and excludes the next midnight
        data_filter.range_filter("cloud_cover", lte=max_cloud_cover),
        data_filter.permission_filter(), # only include the scenes with download permision
    ]

    # Additional filters selected by the user

    if standard_quality_only: # only use the optional filters when they are enabled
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

    async def search(): # uses the api key and filters from the search_scenes
        """
        Retrieve matching scenes using an authenticated async session.

        Use the filters, search limit and API key from search_scenes.

        Returns
        -------
        list of dict
            Scene metadata returned by the Planet Data API.
        """

        async with Session(auth=Auth.from_key(api_key)) as session: # this opens and will close the API session

            client = session.client("data")

            return [
                scene
                async for scene in client.search( # collect scenes asyncronously as they come back [1],[2]'[10]
                    [ITEM_TYPE], data_filter.and_filter(filters), limit=limit # makes all filters apply together
                )
            ]

    return _run(search()) # runs the async search from our normal function


# ----------------------------------------------------------
# AOI Coverage Function
# ----------------------------------------------------------


def check_aoi_coverage(aoi, scenes):
    """
    Estimate the fraction of the AOI covered by scene footprints.

    Merge footprints before calculating their intersection with the AOI
    so that areas covered by more than one scene are not counted twice.

    Parameters
    ----------
    aoi : geopandas.GeoDataFrame or dict
        Area of interest accepted by normalize_aoi, with nonzero area.
    scenes : list of dict
        Planet scene records containing GeoJSON footprint geometries.

    Returns
    -------
    float
        Approximate fraction of AOI covered, from 0 to 1. Returns 0.0
        if the scene list is empty.

    Raises
    ------
    ValueError
        If AOI validation fails.
    ZeroDivisionError
        If the AOI has zero area.

    Notes
    -----
    Areas are computed in geographic coordinates, not an equal-area CRS.
    This is an approximate footprint measure, not the cloud free coverage [7].

    Author: Malcolm
    """

    if not scenes:
        return 0.0

    polygon = shape(normalize_aoi(aoi))

    footprints = unary_union([shape(scene["geometry"]) for scene in scenes]) # merge footprints

    return polygon.intersection(footprints).area / polygon.area # aproximate the area coverage


# ----------------------------------------------------------
# Order Function - Composite and Clip
# ----------------------------------------------------------


def order_composite(
    aoi, scenes, out_dir, product_bundle="analytic_sr_udm2", dry_run=True, api_key=None
):
    """
    Preview or download the clipped and harmonized PlanetScope composite.

    Build and orders API request from the selected scenes. If requested,
    submit the order, monitor its state and download its resulting files.

    Parameters
    ----------
    aoi : geopandas.GeoDataFrame or dict
        Clipping geometry accepted by normalize_aoi.
    scenes : list of dict
        Selected Planet scene records containing IDs and properties.
    out_dir : str or pathlib.Path
        Directory where order files will be downloaded.
    product_bundle : str, optional
        Planet product bundle. Default is "analytic_sr_udm2".
    dry_run : bool, optional
        Print the request without submitting it when True (default).
    api_key : str or None, optional
        Planet API key. A non-empty key is required, even for a preview.

    Returns
    -------
    list of pathlib.Path or None
        Absolute paths to nonempty imagery TIFFs excluding UDM files,
        or None when dry_run is True.

    Raises
    ------
    ValueError
        If no scenes or API key are supplied, or AOI validation fails.
    RuntimeError
        If the order returns an unsuccessful state or no matching TIFF
        files are found after download.

    Notes
    -----
    Real orders can consume quota. A partial order is accepted with a
    warning. Other API and filesystem errors propagate to the caller.
    See references [1],[2],[8].

    Author: Malcolm
    """

    if not scenes:
        raise ValueError("No scenes selected.")

    if not api_key:
        raise ValueError("Planet API key required.")

    # Put lower-cloud scenes last in the mosaic.
    scenes = sorted(
        scenes, key=lambda x: x["properties"].get("cloud_cover", 1), reverse=True #lambda sorts the cloudiest first and make the missing values count as 100%
    ) # the less cloudy scenes go to the top of the composite

    # building the order [1],[2],[8]
    request = order_request.build_request(
        name="WheresMyWater_composite",
        products=[
            order_request.product(
                [scene["id"] for scene in scenes], product_bundle, ITEM_TYPE # pullout the Ids of all the scenes chosen
            )
        ],
        tools=[
            order_request.harmonize_tool(target_sensor="Sentinel-2"), # make reflectance match sentinel - 2
            order_request.clip_tool(normalize_aoi(aoi)), # clips the imagery to our AOI [8]
            order_request.composite_tool(), # makees the composite
        ],
    )

    # "Preview" the order without downloading first
    if dry_run:
        print("\nORDER PREVIEW - no download or quota used:")
        print(json.dumps(request, indent=2))
        return None

    # Create and display the absolute path
    output_path = Path(out_dir).expanduser().resolve()
    output_path.mkdir(parents=True, exist_ok=True)

    print("Output folder:", output_path)

    async def download():
        """
        Submit and download the Planet imagery order.

        Use the request, output directory and API key from order_composite.

        Returns
        -------
        list of pathlib.Path
            Absolute paths to downloaded nonempty imagery TIFFs, excluding UDMs.

        Raises
        ------
        RuntimeError
            If the returned order state is unsuccessful or imagery is missing.
        """

        async with Session(auth=Auth.from_key(api_key)) as session: # open the session

            client = session.client("orders")

            # Actually submit the order and display processing progress
            print("\nSubmitting order to Planet...")

            with reporting.StateBar(state="creating") as bar: # progress bar from the Planet SDK example [1],[2]

                order = await client.create_order(request) # wait for the order to go through before doing anything
                order_id = order["id"]

                bar.update(state="created", order_id=order_id)

                state = await client.wait( 
                    order_id, delay=10, max_attempts=360, callback=bar.update_state # checks the order every 10 seconds and sends updates as things change [1],[2]
                )

            print("Final order status:", state)

            # check on the order
            if state not in ("success", "partial"): 
                details = await client.get_order(order_id)
                print(json.dumps(details, indent=2))
                raise RuntimeError(f"Planet order ended with status: {state}")

            if state == "partial":
                print("Warning: Some imagery was not delivered.")

            # Download the full completed order from planet
            print("\nDownloading imagery...")

            files = await client.download_order(
                order_id, directory=output_path, progress_bar=True # uses the SDK download progress bar [1],[2]
            )

            # Find all the imagery files
            imagery_files = [ # keeps only the usable imagery files {10]
                Path(file).resolve()
                for file in files
                if Path(file).suffix.lower() in (".tif", ".tiff")
                and "udm" not in Path(file).name.lower() # leaves out the usable data masks 
                and Path(file).is_file()
                and Path(file).stat().st_size > 0 # skips empty files
            ]

            if not imagery_files:
                raise RuntimeError("Order downloaded but no imagery TIFF was found.")

            print("\nImagery successfully downloaded:")

            for file in imagery_files:
                print(file)

            return imagery_files

    return _run(download()) # run the async download from our normal function


# ----------------------------------------------------------
# Optional Config Inputs
# ----------------------------------------------------------


def optional_number(value):
    """
    Convert an optional configuration string to a floating-point number.

    Parameters
    ----------
    value : str
        Numeric text or an empty/whitespace-only string.

    Returns
    -------
    float or None
        Converted number, or None if the input is blank.

    Raises
    ------
    ValueError
        If a nonblank input cannot be converted to float.
        
    Author: Malcolm
    """

    if value.strip() == "": # allows user to leave value blank to denote that they do not want this filter
        return None

    return float(value)


def optional_azimuth(value):
    """
    Convert an optional azimuth string to an ordered range in degrees.

    Parameters
    ----------
    value : str
        Two comma-separated numbers (e.g. "90,180") or a blank string.

    Returns
    -------
    tuple of float or None
        Lower and upper azimuth limits, or None if the input is blank.

    Raises
    ------
    ValueError
        If the input does not contain exactly two numbers, or if the
        limits do not satisfy 0 <= low <= high <= 360.

    Notes
    -----
    Ranges crossing north (e.g. 350 to 10 degrees) are not supported.
    
    Author: Malcolm
    """

    if value.strip() == "": # blank means do not include in filter
        return None

    low, high = [float(x) for x in value.split(",")]

    if not 0 <= low <= high <= 360:
        raise ValueError("Invalid azimuth range.")

    return low, high


# %% Stella

"""
Hydrological processing
"""


def proc_dem(dem_name, wkdir):
    """
    Preprocesses the DEM so it can be read by Whitebox Workflows.

    Specifically it changes the Predictor of the raster and reprojects it to
    EPSG: 3578

    Author: Stella

    Parameters
    ----------
    dem_name : str
        name of the DEM file not including the .tif ending.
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

    # creating fixed DEM
    gdal.Translate(
        f"{testing_dem_path}_fixed.tif",
        f"{testing_dem_path}.tif",
        options=translate,
    )

    # projecting fixed DEM to Yukon Albers (in case it is not yet)
    gdal.Warp(
        f"{testing_dem_path}_proj.tif",
        f"{testing_dem_path}_fixed.tif",
        dstSRS="EPSG:3578",
        resampleAlg="bilinear",
    )


def stream_gen(wkdir, dem_file, threshold):
    """
    Processes preprocessed DEM to create stream network and other intermediate outputs.
    Outputs are saved to wkdir

    Code inspired by whitebox workflow documentation:
        https://www.whiteboxgeo.com/manuals/api/python/spatial-hydrology.html

    Author: Stella

    Parameters
    ----------
    dem_file : str
        Name of the preprocessed DEM file, not including the .tif ending
    threshold : int or float
        Flow accumulation threshold in number of cells.
    wkdir : str
        Absolute path of folder where outputs should be saved

    Returns
    -------
    None
    """

    # creating whitebox environment
    wbe = wbw.WbEnvironment()
    wbe.working_directory = wkdir

    # creating whitebox toolbox env so the olympic smoothing tool can be used
    wbt = whitebox.WhiteboxTools()

    # wbt requires a working dir to put the outputs
    wbt.set_working_dir(wkdir)

    # reading in DEM raster to environment
    dem = wbe.read_raster(dem_file)

    # specifying no data value
    wbe.conversion.raster_vector_conversion.set_nodata_value(
        input=dem, back_value=0, output="dem_nodata.tif"
    )

    # olympic smoothing filter to remove noise
    # the filter size is rather arbitrary at this point, could be experimented with
    wbt.olympic_filter(
        i="dem_nodata.tif", filterx=5, filtery=5, output="olympic_dem.tif"
    )

    # reading in output to wbe environment
    olympic_dem = wbe.read_raster("olympic_dem.tif")

    # DEM depressions are breached and then filled
    # breach distance is currently the default shown in the whitbox documentation
    wbe.hydrology.depressions_storage.breach_depressions_least_cost(
        dem=olympic_dem,
        dist=50,
        fill_deps=True,
        output="breached.tif",
    )

    # reading in breach and filled dem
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

    # convert to vector
    wbe.streams.network_extraction.raster_streams_to_vector(
        streams=strahler_streams, d8_pntr=d8_pntr, output="streams.gpkg"
    )


# %% Charles
# -----------------------------------------------------------
# AOI, watershed intersection, and output directory tools
# Charles
# -----------------------------------------------------------


def aoi_selector(xmin, ymin, xmax, ymax, crs="EPSG:3578"):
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
        The projection desired. The default is "EPSG:3578".

    Author: Charles

    Returns
    -------
    A defined bounding box

    """

    if xmin >= xmax or ymin >= ymax:
        raise ValueError("Invalid AOI bounding coordinates.")

    bounding_box = box(xmin, ymin, xmax, ymax)

    aoi = gpd.GeoDataFrame({"id": [1]}, geometry=[bounding_box], crs=crs)

    return aoi


def find_watershed_files(directory):
    """
    Identify and retrieve GeoPackage files from a specified directory.

    Searches the input directory for ".gpkg" files
    and creates a dictionary containing watershed names and
    their corresponding file paths.

    Author: Charles

    Parameters
    ----------
    directory : str
    Path to the directory containing watershed GeoPackage files.

    Returns
    -------
    Dictionary where keys are watershed names,
    and values are their corresponding file paths.

    """

    directory = Path(directory)

    if not directory.is_dir():
        raise FileNotFoundError(f"Watershed directory does not exist: {directory}")

    watersheds = {}

    for filepath in directory.iterdir():

        if filepath.is_file() and filepath.suffix.lower() == ".gpkg":
            watersheds[filepath.stem] = str(filepath)

    if not watersheds:
        raise FileNotFoundError(f"No GeoPackage files found in {directory}")

    return watersheds


def shedfinder(aoi, watersheds):
    """
    Finds watersheds that intersect the chosen AOI

    Function reads and transforms the gpkg files and then selects watersheds
    that intersect with the AOI.

    Author: Charles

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

    for name, filepath in watersheds.items():

        watershed = gpd.read_file(filepath)

        if watershed.crs is None:
            raise ValueError(f"Watershed {name} has no defined CRS.")

        aoi_projected = aoi.to_crs(watershed.crs)

        selection = watershed[
            watershed.intersects(aoi_projected.geometry.iloc[0])
        ].copy()

        intersections[name] = selection

        print(f"{name}: {len(selection)} intersecting features")

    return intersections


def watershedfiler(intersections, desired_output_directory):
    """
    Finds watersheds that intersect the chosen AOI

    Function reads and transforms the gpkg files and then selects watersheds
    that intersect with the AOI.

    Author: Charles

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

    output_directory = Path(desired_output_directory)

    output_directory.mkdir(parents=True, exist_ok=True)

    saved_files = []

    for name, watershed in intersections.items():

        if watershed.empty:
            print(f"Skipping {name}: no intersecting features.")
            continue

        output_file = output_directory / f"{name}_selected.gpkg"

        watershed.to_file(output_file, driver="GPKG")

        saved_files.append(str(output_file))

        print(f"Saved: {output_file}")

    return saved_files


def select_watersheds(aoi, input_directory, output_directory):
    """
    Select and save all the watershed features which intersect the AOI.

    Calls on the other functions to select intersecting watersheds and save
    them into an output directory.

    Author: Charles

    Parameters
    ----------
    aoi : geopandas.GeoDataFrame
        GeoDataFrame containing the user-defined area of interest.

    input_directory : str
        Path to the directory containing the input watershed
        GeoPackages

    output_directory : str
        Path to the directory where the selected watershed
        GeoPackage files will be saved.

    Returns
    -------
    list
        A list of file paths to the saved GeoPackage files
        containing watershed features that intersect the AOI.

    Raises
    ------
    FileNotFoundError
        If the input directory does not exist, or contains zero
        GeoPackage files.

    ValueError
        If a watershed is not projected

    Author: Charles
    """
    watersheds = find_watershed_files(input_directory)

    intersections = shedfinder(aoi, watersheds)

    selected_files = watershedfiler(intersections, output_directory)

    return selected_files


def watershed_mosaicker(selected_watersheds):
    """
    Turn the selected watersheds into one polygon

    Parameters
    ----------
    selected_watersheds : list
        File paths to the watersheds GPKG files selected by the last tool.

    Returns
    -------
    GeoDataFrame
        Large watershed polygon
    """

    watershed_polygons = []

    for filepath in selected_watersheds:

        watershed = gpd.read_file(filepath)

        if watershed.empty:
            continue

        if watershed.crs is None:
            raise ValueError(f"Watershed has no CRS: {filepath}")

        watershed = watershed.to_crs("EPSG:3578")

        geometries = watershed.geometry.dropna()
        geometries = geometries[~geometries.is_empty]

        for geometry in geometries:
            watershed_polygons.append(geometry)

    if not watershed_polygons:
        raise ValueError("No watersheds")

    watershed_boundary = unary_union(watershed_polygons)

    watershed_aoi = gpd.GeoDataFrame(
        {"id": [1]}, geometry=[watershed_boundary], crs="EPSG:3578"
    )

    return watershed_aoi


def output_downloader(
    output_directory, selected_watersheds, hydrology_outputs, imagery_files
):
    """
    Organize and copy all generated files into a final
    output directory.

    This function collects the outputs produced throughout the code.
    Files are copied into separate subdirectories so that they are
    automatically organized into a partitioned data structure!

    Author: Charles

    Parameters
    ----------
    output_directory : str or pathlib.Path
        Path to the main directory where all final project output files
        will be stored.

    selected_watersheds : list
        List of file paths to the GeoPackage files containing
        those watershed features selected through AOI intersection.

    hydrology_outputs : dict
        Dictionary containing the names and file paths of the
        hydrological analysis outputs, including raster and
        vector datasets.

    imagery_files : list
        List of file paths to the Planet imagery files downloaded
        through Planet API.

    Returns
    -------
    dict
        Dictionary containing the file paths of the copied outputs,
        organized into three categories:

        - watersheds : a list of all the saved watershed file paths.
        - hydrology : a dictionary of the saved hydrological file paths.
        - imagery : a list of the saved Planet imagery file paths.

    Raises
    ------
    FileNotFoundError
        If one of the hydrological rasters or vectors is nonexistent.

    """

    output_directory = Path(output_directory)
    output_directory.mkdir(parents=True, exist_ok=True)

    output_files = {}

    watershed_directory = output_directory / "Watersheds"
    watershed_directory.mkdir(exist_ok=True)

    # All of the intersecting watersheds

    final_watersheds = []

    for filepath in selected_watersheds:
        source = Path(filepath)

        if source.is_file():
            destination = watershed_directory / source.name
            destination.write_bytes(source.read_bytes())
            final_watersheds.append(str(destination))

    output_files["watersheds"] = final_watersheds

    # Hydrological rasters and vectors

    hydrology_directory = output_directory / "Hydrological_Analysis_Files"
    hydrology_directory.mkdir(exist_ok=True)

    final_hydro = {}

    for name, filepath in hydrology_outputs.items():
        source = Path(filepath)

        if source.is_file():
            destination = hydrology_directory / source.name
            destination.write_bytes(source.read_bytes())
            final_hydro[name] = str(destination)
        else:
            raise FileNotFoundError("No hydrological output file")

    output_files["hydrology"] = final_hydro

    # Planet API mosaicked imagery

    planet_directory = output_directory / "Planet_Imagery"
    planet_directory.mkdir(exist_ok=True)

    output_imagery = []

    for filepath in imagery_files:
        source = Path(filepath)

        if source.is_file():
            destination = planet_directory / source.name
            destination.write_bytes(source.read_bytes())
            output_imagery.append(str(destination))

    output_files["imagery"] = output_imagery

    return output_files


# %% Config function


def getconfig(cfg_path):
    """
    Open config file and read contents.

    Based on function athored by Derek Mueller
    Edited by Stella McTaggart, Malcolm Smith Robson, and Charles Pianosi


    Parameters
    ----------
    cfg_path : str
        path to config file

    Returns
    -------
    config: tuple
        directory, threshold, dem_name, planet_settings,
        run_planet, run_hydro

    """
    cfg = os.path.expanduser(cfg_path)
    config = RawConfigParser()  # run the parser

    try:
        config.read(cfg)  # read file
        # now get the variables stored in the config file
        # there are 5 categories - Input, Dir, Hydro, Planet, and Run

        # variables necessary for hydro sections
        directory = config.get("Dir", "directory")
        threshold = config.get("Hydro", "flow_accum_threshold")
        # this should not be necessary once Samuel's code is added
        dem_name = config.get(
            "Input", "dem_file", fallback=""
        )  # fallback allows the user to use a dir containing the dems instesd of just the dem
        dem_tiles_directory = config.get("Input", "dem_tiles_directory", fallback="")

        # AOI settings
        aoi_definition = {
            "xmin": config.getfloat("AOI", "xmin"),
            "ymin": config.getfloat("AOI", "ymin"),
            "xmax": config.getfloat("AOI", "xmax"),
            "ymax": config.getfloat("AOI", "ymax"),
            "crs": config.get("AOI", "crs", fallback="EPSG:3578"),
        }

        # Watershed files used for the processing
        watershed_files = {
            "input_directory": config.get("Watershed", "input_directory"),
            "output_directory": config.get("Watershed", "output_directory"),
        }

        # Flow accumulation threshold
        threshold = config.getint("Hydro", "flow_accum_threshold")

        # API Variables
        start = config.get("Planet", "start_date")
        end = config.get("Planet", "end_date")
        cloud = config.getfloat("Planet", "max_cloud_cover")
        view = optional_number(config.get("Planet", "max_view_angle"))
        sun_az = optional_azimuth(config.get("Planet", "sun_azimuth_range"))
        sat_az = optional_azimuth(config.get("Planet", "satellite_azimuth_range"))
        sun_elev = optional_number(config.get("Planet", "min_sun_elevation"))
        quality = config.getboolean("Planet", "standard_quality_only")
        min_cover = config.getfloat("Planet", "min_aoi_coverage")
        limit = config.getint("Planet", "search_limit")
        count = config.getint("Planet", "max_scenes")
        bundle = config.get("Planet", "product_bundle")
        output = config.get("Planet", "output_folder")
        submit_order = config.getboolean("Planet", "submit_order")

        # Store Planet variables together in a dictionary so I dont have to pass all the arguements between functions

        planet_settings = {
            "start": start,
            "end": end,
            "cloud": cloud,
            "view": view,
            "sun_az": sun_az,
            "sat_az": sat_az,
            "sun_elev": sun_elev,
            "quality": quality,
            "min_cover": min_cover,
            "limit": limit,
            "count": count,
            "bundle": bundle,
            "output": output,
            "submit_order": submit_order,
        }

        # Choose which components to run
        # we can delete this when we are done testing but I think it's useful to have
        run_planet = config.getboolean("Run", "run_planet")
        run_hydro = config.getboolean("Run", "run_hydro")

    except Exception as error:
        print("Trouble reading config file, please check the file and path are valid\n")
        print(error)
        sys.exit(1)

    return (
        # stella
        directory,
        threshold,
        dem_name,
        # malcolm
        planet_settings,
        run_planet,
        run_hydro,
        # Charlie
        aoi_definition,
        watershed_files,
        # Samuel
        dem_tiles_directory,
    )


# %% Final Planet function


# ===========================================================
# Planetimaginator3000 function
# ===========================================================
def planet_imagery(aoi, planet_settings, directory):
    """
    Run the Planet imagery workflow using configuration settings.

    Prompt for an API key, validate settings, search and rank scenes by
    cloud cover, preview the composite order and optionally download it.

    Parameters
    ----------
    aoi : geopandas.GeoDataFrame or dict
        Watershed area of interest accepted by normalize_aoi.
    planet_settings : dict
        Parsed Planet configuration values: start and end dates; cloud
        and min_cover percentages; view, sun_az, sat_az and sun_elev
        filters in degrees (or None); quality flag; limit and count scene
        limits; bundle name; output folder; and submit_order flag.
    directory : str or pathlib.Path
        Base working directory used to resolve the imagery output folder.

    Returns
    -------
    list of pathlib.Path or None
        Paths to downloaded imagery on success, an empty list for a
        preview-only run, or None when no scenes meet the search criteria.

    Raises
    ------
    ValueError
        If the API key is missing, the AOI is invalid, or configuration
        values fail validation.
    KeyError
        If a required configuration key is missing.
    RuntimeError
        If order processing fails as described in order_composite.

    Notes
    -----
    The minimum footprint coverage filter is applied to each scene, not
    only to the final composite. [8],[9]

    Author: Malcolm
    """

    print("\n=== WheresMyWater: Planet Imagery Finder ===")

    # API key entry
    api_key = getpass("Planet API key: ").strip() # 

    if not api_key:
        raise ValueError("A Planet API key is required.")

    # Receive AOI from Charles's module
    aoi = normalize_aoi(aoi)

    print("AOI received and successfully processed.")

    # Receive imagery filters from the configuration file

    start = planet_settings["start"]
    end = planet_settings["end"]
    cloud = planet_settings["cloud"]
    view = planet_settings["view"]
    sun_az = planet_settings["sun_az"]
    sat_az = planet_settings["sat_az"]
    sun_elev = planet_settings["sun_elev"]
    quality = planet_settings["quality"]
    min_cover = planet_settings["min_cover"]
    limit = planet_settings["limit"]
    count = planet_settings["count"]
    bundle = planet_settings["bundle"]
    submit_order = planet_settings["submit_order"]

    # Output directory
    output = (Path(directory) / planet_settings["output"]).expanduser().resolve()

    # Validate configuration inputs

    if date.fromisoformat(end) < date.fromisoformat(start):
        raise ValueError("End date cannot be before start date.")

    if not 0 <= cloud <= 100:
        raise ValueError("Cloud cover must be between 0 and 100.")

    if not 0 <= min_cover <= 100:
        raise ValueError("AOI coverage must be between 0 and 100.")

    if limit < 1 or count < 1:
        raise ValueError("Scene limits must be positive.")

    if view is not None and not 0 <= view <= 90:
        raise ValueError("View angle must be between 0 and 90.")

    if sun_elev is not None and not -90 <= sun_elev <= 90:
        raise ValueError("Invalid sun elevation.")

    if bundle not in ("analytic_sr_udm2", "analytic_8b_sr_udm2"):
        raise ValueError("Invalid Planet product bundle.")

    print("Imagery will be saved to:", output)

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
            standard_quality_only=quality,
            limit=limit,
            api_key=api_key,
            max_view_angle=view,
            satellite_azimuth_range=sat_az,
            min_sun_elevation=sun_elev,
        )

    except Exception as error:
        print("Search failed:", error)
        print("Check your API key, filters and Planet permissions.")
        raise

    print("Scenes found:", len(scenes))

    if not scenes:
        return

    # ------------------------------------------------------
    # Check image coverage
    # ------------------------------------------------------

    polygon = shape(aoi)

    suitable = [ # keep al the scenes that meet the minimum footprint ceverage [7],10]
        scene
        for scene in scenes
        if (polygon.intersection(shape(scene["geometry"])).area / polygon.area * 100)
        >= min_cover # checks each scene individually (this checks each whole scene, not just the cloud free parts)
    ]

    # Select scenes with the lowest cloud cover first
    suitable.sort(key=lambda x: x["properties"].get("cloud_cover", 1)) # Lambda sorts by cloud cover and makes missing values 100% [10]

    selected = suitable[:count] # only keep the number of scenes requested by the user based on their imput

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

    # Preview your order
    order_composite(aoi, selected, output, bundle, dry_run=True, api_key=api_key)

    # ------------------------------------------------------
    # Double check before downloading
    # ------------------------------------------------------

    if not submit_order: # only orders if user enabled it in the config file
        print("Preview only. No order submitted.")
        return []

    print("\nReal Planet orders may use quota or incur charges.")

    try:
        files = order_composite(
            aoi, selected, output, bundle, dry_run=False, api_key=api_key
        )

        print("Downloaded:", files)
        return files

    except Exception as error:
        print("Order/download failed:", error)
        print("Check your Planet account before retrying.")
        raise


# %% Main function
# ==========================================================
# Main Program - Combined Group Components
# ==========================================================


def main():
    """Run the combined WheresMyWater tool.

    Authors: Malcolm, Stella, Samuel, Charles
    """

    # Getting parameters from config file

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "configfile",
        nargs="?",
        default=str(Path(__file__).resolve().parent / "config_test.cfg"),
        help="Enter the full path and name of your config file",
    )

    args = parser.parse_args()
    configfile = args.configfile

    # Get all variables from config file

    (
        directory,
        threshold,
        dem_name,
        planet_settings,
        run_planet,
        run_hydro,
        aoi_definition,
        watershed_files,
        dem_tiles_directory,
    ) = getconfig(configfile)

    # Prepare working directory

    directory = (
        Path(configfile).resolve().parent / Path(directory).expanduser()
    ).resolve()

    directory.mkdir(parents=True, exist_ok=True)

    run_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

    print("\n=== WheresMyWater ===")
    print("Working directory:", directory)
    # -------------------------------------------------------
    # Charles' AOI selection
    # -------------------------------------------------------

    aoi = aoi_selector(
        aoi_definition["xmin"],
        aoi_definition["ymin"],
        aoi_definition["xmax"],
        aoi_definition["ymax"],
        aoi_definition["crs"],
    )

    # Find watersheds intersecting the AOI
    watershed_input = (directory / watershed_files["input_directory"]).resolve()

    watershed_output = (
        directory / watershed_files["output_directory"] / run_id
    ).resolve()

    selected_watersheds = select_watersheds(aoi, watershed_input, watershed_output)

    if not selected_watersheds:
        raise ValueError("No watersheds intersect the AOI.")

    print("Selected watersheds:", selected_watersheds)

    watershed_aoi = watershed_mosaicker(selected_watersheds)

    print("Unified watershed polygon has been created")

    threshold_int = int(threshold)

    print("\n=== WheresMyWater ===")
    print("Working directory:", directory)

    # Store outputs for other group members

    imagery_files = []
    hydro_outputs = {}

    # ------------------------------------------------------
    # Samuel's DEM component
    # ------------------------------------------------------

    if run_hydro:

        print("\nStarting DEM preparation...")

        dem_output = directory / "hydrology_work" / run_id
        dem_output.mkdir(parents=True, exist_ok=True)

        # Mosaic DEM tiles if a tile directory is supplied
        if dem_tiles_directory:

            dem_input = directory / dem_tiles_directory

            merged_dem = mosaic(str(dem_input), str(dem_output))

        # Otherwise use an existing DEM
        else:

            if not dem_name:
                raise ValueError("No DEM input specified.")

            merged_dem = directory / dem_name

            if not merged_dem.suffix:
                merged_dem = merged_dem.with_suffix(".tif")

        if not Path(merged_dem).is_file():
            raise FileNotFoundError(merged_dem)

        # Clip the DEM using Charles's AOI
        clipped_dem = clip_image(str(merged_dem), watershed_aoi, str(dem_output))

        print("DEM preparation completed.")

    # ------------------------------------------------------
    # Stella's hydrological processing component
    # ------------------------------------------------------
    if run_hydro:
        print("\nStarting hydrological processing...")

        dem_path = Path(clipped_dem)
        dem_name = dem_path.stem
        hydro_directory = str(dem_path.parent)

        original_directory = os.getcwd()

        try:
            proc_dem(dem_name, hydro_directory)
            stream_gen(hydro_directory, f"{dem_name}_proj.tif", threshold=threshold_int)
        finally:
            os.chdir(original_directory)

        # Store hydrological output paths

        hydro_outputs = {
            "flow_accumulation": str(dem_path.parent / "flow_accum.tif"),
            "stream_raster": str(dem_path.parent / "stream_raster.tif"),
            "stream_vector": str(dem_path.parent / "streams.gpkg"),
        }

        for file in hydro_outputs.values():
            if not Path(file).is_file():
                raise FileNotFoundError(file)

        print("Hydrological processing completed.")

    # ------------------------------------------------------
    # Malcolm's Planet imagery component
    # ------------------------------------------------------

    if run_planet:
        watershed_aoi_bbox = box(*watershed_aoi.total_bounds)
        aoi_bbox_gdf = gpd.GeoDataFrame(
            geometry=[watershed_aoi_bbox], crs=watershed_aoi.crs
        )

        print("\nStarting Planet imagery component...")
        imagery_files = planet_imagery(aoi_bbox_gdf, planet_settings, directory) or [] # uses empty list if no scenes are found
        print("Planet imagery component finished.")

    # ------------------------------------------------------
    # Combined outputs
    # ------------------------------------------------------

    results = {"imagery_files": imagery_files, "hydrology": hydro_outputs}

    final_directory = Path(directory) / "Final_Outputs" / run_id

    final_outputs = output_downloader(
        final_directory, selected_watersheds, hydro_outputs, imagery_files
    )

    print("\n=== WheresMyWater Finished ===")
    print("Results:", results)

    return final_outputs


# ----------------------------------------------------------
# Runnith thy program
# ----------------------------------------------------------

if __name__ == "__main__":
    results = main()
