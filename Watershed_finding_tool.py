# -*- coding: utf-8 -*-
"""
Created on Thu Nov 12 20:02:33 2026

@author: charlespianosi
"""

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
    coordinate system and uses Rasterio's mask function
    to extract the raster pixels within the AOI geometry.

    The resulting clipped raster is saved as a GeoTIFF file named
    "dem_clipped.tif" in the specified output directory.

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


if __name__ == "__main__":
    main()
