# -*- coding: utf-8 -*-
"""
Created on Sun Nov 15 11:48:47 2026

@author: tarly

"""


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

    from osgeo import gdal
    import os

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

    gdal.Translate(
        "WorldDEMNeo_DTM_015_N63_50_W135_50_DEM_fixed.tif",
        testing_dem_path,
        options=translate,
    )


# at the moment there is not a way to specify a minimum stream length
# could have an argument that determines what version of the streams is returned (vector or raster)
# could also probably customize it so the user can specify if they want strahlers or not
# may also want to customize the column names
def stream_gen(dem_path, threshold):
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

    import whitebox_workflows as wbw

    # creating whitebox environment
    wbe = wbw.WbEnvironment()

    # reading in raster to environment
    dem = wbe.read_raster(dem_path)

    # filling dem [WILL NEED TO CHECK TO MAKE SURE THE SETTINGS ARE OPTIMIZED, WILL NEED TO DEAL WITH LAKES]
    wbe.hydrology.depressions_storage.fill_depressions(
        dem=dem, flat_increment=0.001, output="dem_filled_output.tif", fill=True
    )

    # read in filled dem
    dem_filled = wbe.read_raster("dem_filled_output.tif")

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
