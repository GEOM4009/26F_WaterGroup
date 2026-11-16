import rasterio as rio
from rasterio.plot import show
from rasterio.merge import merge
import matplotlib.pyplot as plt
import glob
from osgeo import gdal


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

    import whitebox_workflows as wbw

    # creating whitebox environment
    wbe = wbw.WbEnvironment()

    # reading in raster to environment
    dem = wbe.read_raster(dem_file)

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
    # the client wants the flow accumulation raster, streams raster, and streams vector
    # layers



def main(wkdir, dem_file, input_image, threshold):
    

#calling main function
if __name__ == "__main__":
    main()
