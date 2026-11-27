# -*- coding: utf-8 -*-
"""
Created on Sun Nov 15 19:06:22 2026

@author: malcolmsmithrobson
"""


# -*- coding: utf-8 -*-
"""
WheresMyWater - Planet Imagery Finder
GEOM4009 Group Project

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
import geopandas as gpd
from shapely.geometry import shape, mapping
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


# ---------------------------------------------------------
# THIS WILL HAVE TO CHANGE - i tried to fit the aoi into my old code but i can simplify much further
# ---------------------------------------------------------
def normalize_aoi(aoi):
    """
    Convert Charles's GeoDataFrame into a GeoJSON polygon.

    Also accepts a GeoJSON file or an existing polygon.
    Planet requires coordinates in EPSG:4326.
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

    # Extract geometry from GeoJSON features
    if aoi.get("type") == "FeatureCollection":
        polygons = [
            shape(feature["geometry"])
            for feature in aoi["features"]
        ]
        aoi = mapping(unary_union(polygons))

    if aoi.get("type") == "Feature":
        aoi = aoi["geometry"]

    # Check that the result is a valid polygon that planet will like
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
    min_sun_elevation=None
):
    """
    Search for PlanetScope scenes.

    Cloud cover must be a fraction:
    0.05 = 5 percent.
    """

    start = datetime.combine(
        date.fromisoformat(start_date),
        datetime.min.time(),
        timezone.utc
    )

    end = datetime.combine(
        date.fromisoformat(end_date) + timedelta(days=1),
        datetime.min.time(),
        timezone.utc
    )

    if end <= start:
        raise ValueError("End date must follow start date.")

    if not api_key:
        raise ValueError("Planet API key required.")

    filters = [
        data_filter.geometry_filter(normalize_aoi(aoi)),

        data_filter.date_range_filter(
            "acquired", gte=start, lt=end
        ),

        data_filter.range_filter(
            "cloud_cover", lte=max_cloud_cover
        ),

        data_filter.permission_filter()
    ]

    # Additional filters selected by the user

    if standard_quality_only:
        filters.append(data_filter.std_quality_filter())

    if max_view_angle is not None:
        filters.append(
            data_filter.range_filter(
                "view_angle", lte=max_view_angle
            )
        )

    if sun_azimuth_range is not None:
        filters.append(
            data_filter.range_filter(
                "sun_azimuth",
                gte=sun_azimuth_range[0],
                lte=sun_azimuth_range[1]
            )
        )

    if satellite_azimuth_range is not None:
        filters.append(
            data_filter.range_filter(
                "satellite_azimuth",
                gte=satellite_azimuth_range[0],
                lte=satellite_azimuth_range[1]
            )
        )

    if min_sun_elevation is not None:
        filters.append(
            data_filter.range_filter(
                "sun_elevation", gte=min_sun_elevation
            )
        )

    async def search():

        async with Session(
            auth=Auth.from_key(api_key)
        ) as session:

            client = session.client("data")

            return [
                scene async for scene in client.search(
                    [ITEM_TYPE],
                    data_filter.and_filter(filters),
                    limit=limit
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

    footprints = unary_union([
        shape(scene["geometry"]) for scene in scenes
    ])

    return (
        polygon.intersection(footprints).area
        / polygon.area
    )


# ----------------------------------------------------------
# Order Function - Composite and Clip
# ----------------------------------------------------------

def order_composite(
    aoi,
    scenes,
    out_dir,
    product_bundle="analytic_sr_udm2",
    dry_run=True,
    api_key=None
):
    """Preview or download a clipped Planet mosaic."""

    if not scenes:
        raise ValueError("No scenes selected.")
    
    if not api_key:
        raise ValueError("Planet API key required.")
        
    # Put lower-cloud scenes last in the mosaic.
    scenes = sorted(
        scenes,
        key=lambda x: x["properties"].get("cloud_cover", 1),
        reverse=True
    )

    # building the order
    request = order_request.build_request(
        name="WheresMyWater_composite",

        products=[
            order_request.product(
                [scene["id"] for scene in scenes],
                product_bundle,
                ITEM_TYPE
            )
        ],

        tools=[
            order_request.composite_tool(),
            order_request.clip_tool(normalize_aoi(aoi))
        ]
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

        async with Session(
            auth=Auth.from_key(api_key)
        ) as session:

            client = session.client("orders")

            # Actually submit the order
            print("\nSubmitting order to Planet...")
            order = await client.create_order(request)

            order_id = order["id"]

            print("Order ID:", order_id)
            print("Waiting for Planet to process imagery...")
            
            # Cool status display
            state = await client.wait(
                order_id,
                delay=10,
                max_attempts=360,
                callback=print)
            
            print("Final order status:", state)
            
            # check on the order
            if state not in ("success", "partial"):
                details = await client.get_order(order_id)
                print(json.dumps(details, indent=2))
                raise RuntimeError(
                    f"Planet order ended with status: {state}"
                )

            if state == "partial":
                print("Warning: Some imagery was not delivered.")
            
            # Download the full completed order from planet
            print("\nDownloading imagery...")

            files = await client.download_order(
                order_id,
                directory=output_path,
                progress_bar=True
            )
            
            # Find all the imagery files
            imagery_files = [
                Path(file).resolve()
                for file in files
                if Path(file).suffix.lower() in (".tif", ".tiff")
                and "udm" not in Path(file).name.lower()
                and Path(file).is_file()
                and Path(file).stat().st_size > 0
            ]

            if not imagery_files:
                raise RuntimeError(
                    "Order downloaded but no imagery TIFF was found."
                )

            print("\nImagery successfully downloaded:")

            for file in imagery_files:
                print(file)

            return imagery_files
    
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
            low, high = [
                float(x) for x in answer.split(",")
            ]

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

def main(aoi=None):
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
            "coordinates": [[
                [-75.75, 45.35],
                [-75.60, 45.35],
                [-75.60, 45.45],
                [-75.75, 45.45],
                [-75.75, 45.35]
            ]]
        }

        print("AOI must use WGS84 longitude/latitude (EPSG:4326).")

        path = input(
            "AOI GeoJSON path (e.g. E:\\GIS\\aoi.geojson); "
            "Enter = sample Ottawa AOI: "
        ).strip().strip('"')

        aoi = path if path else sample_aoi

    aoi = normalize_aoi(aoi)

    # ------------------------------------------------------
    # User chooses all the imagery filters
    # ------------------------------------------------------

    print("\n--- Choose Planet imagery filters ---")

    start = ask_date(
        "Start date (YYYY-MM-DD, e.g. 2025-08-15): "
    )

    end = ask_date(
        "End date (YYYY-MM-DD, e.g. 2025-08-30): "
    )

    while end < start:
        print("End date must not be before start date.")
        end = ask_date(
            "End date (YYYY-MM-DD, e.g. 2025-08-30): "
        )

    cloud = ask_number(
        "Maximum cloud cover % (e.g. 5 means 5%) [10]: ",
        10
    )

    view = ask_number(
        "Maximum view angle degrees (e.g. 15; Enter = no limit): ",
        None, 0, 90
    )

    sun_az = ask_azimuth(
        "Sun azimuth min,max degrees (e.g. 120,200; Enter = skip): "
    )

    sat_az = ask_azimuth(
        "Satellite azimuth min,max degrees (e.g. 100,250; Enter = skip): "
    )

    sun_elev = ask_number(
        "Minimum sun elevation degrees (e.g. 25; Enter = skip): ",
        None, -90, 90
    )

    quality = input(
        "Standard-quality images only? (yes/no) [yes]: "
    ).strip().lower()

    while quality not in ("", "yes", "no", "y", "n"):
        quality = input(
            "Enter yes or no [yes]: "
        ).strip().lower()

    min_cover = ask_number(
        "Minimum AOI covered by EACH scene % [0]: ",
        0
    )

    limit = int(ask_number(
        "Max search results (whole number, e.g. 100) [100]: ",
        100, 1, 10000
    ))

    count = int(ask_number(
        "Max scenes to order (whole number, e.g. 10) [10]: ",
        10, 1, 1000
    ))

    print("\nBundle options:")
    print("1 = 4-band surface reflectance")
    print("2 = 8-band surface reflectance")

    bundle_choice = input(
        "Choose 1 or 2 [1]: "
    ).strip()

    while bundle_choice not in ("", "1", "2"):
        bundle_choice = input(
            "Enter 1 or 2 [1]: "
        ).strip()

    if bundle_choice == "2":
        bundle = "analytic_8b_sr_udm2"
    else:
        bundle = "analytic_sr_udm2"

    output = input(
        "Output folder (e.g. E:\\GIS\\planet_output) "
        "[planet_output]: "
    ).strip()

    if output == "":
        output = path.home() / "planet_output"
        
    output = Path(output.strip('"') if isinstance(
        output, str
    ) else output).expanduser().resolve()
    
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
            standard_quality_only=quality not in ("no", "n"),
            limit=limit,
            api_key=api_key,
            max_view_angle=view,
            satellite_azimuth_range=sat_az,
            min_sun_elevation=sun_elev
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
        scene for scene in scenes
        if (
            polygon.intersection(
                shape(scene["geometry"])
            ).area / polygon.area * 100
        ) >= min_cover
    ]

    # Select scenes with the lowest cloud cover first

    suitable.sort(
        key=lambda x: x["properties"].get("cloud_cover", 1)
    )

    selected = suitable[:count]

    print("Selected scenes:", len(selected))

    for scene in selected:

        cloud_value = scene["properties"].get("cloud_cover")

        if cloud_value is not None:
            cloud_text = f"{cloud_value * 100:.1f}%"
        else:
            cloud_text = "unknown"

        print(
            scene["id"],
            "|", scene["properties"].get("acquired"),
            "| cloud", cloud_text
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

    order_composite(
        aoi,
        selected,
        output,
        bundle,
        dry_run=True,
        api_key=api_key
    )

    # ------------------------------------------------------
    # Double check before downloading
    # ------------------------------------------------------

    print("\nReal Planet orders may use quota or incur charges.")

    confirm = input(
        "Type ORDER to download; Enter to stop: "
    ).strip()

    if confirm != "ORDER":
        print("Stopped. No order submitted.")
        return

    try:
        files = order_composite(
            aoi,
            selected,
            output,
            bundle,
            dry_run=False,
            api_key=api_key
        )

        print("Downloaded:", files)

# PUT BACK WHEN YOU OUTPUT THE FINAL PRODUCT DUDE!!!
#    except Exception as error:
#        print("Order/download failed:", error)
#        print("Check your Planet account before retrying.")
    
    except Exception as error:
        print("Order/download failed:", error)
        raise

# ----------------------------------------------------------
# Runnith thy program
# ----------------------------------------------------------

if __name__ == "__main__":
    main()
