"""Weather cache contract and renderer parity; all provider I/O is explicit fake."""
import contextlib
import copy
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
import types
from unittest import mock

# The workspace has no requests package. This explicit provider adapter permits
# isolated cache/renderer tests; any accidental HTTP call fails immediately.
try:
    import requests
except ImportError:
    class ProviderSession:
        def __init__(self):self.headers={}
        def get(self,*args,**kwargs):raise AssertionError('No real HTTP provider in isolated tests')
    sys.modules['requests']=types.SimpleNamespace(Session=ProviderSession)

ROOT=Path(__file__).resolve().parents[1]
SOURCE=Path(os.environ.get('WEATHER_MODULE_PATH',str(ROOT/'config/hypr/UserScripts/Weather.py')))
def load(path,name):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);return m
w=load(SOURCE,'weather_under_test')

def forecast(lat=45.,lon=-75.,temperature=12.):
    return {'latitude':lat,'longitude':lon,'current':{'temperature_2m':temperature,'apparent_temperature':10,'relative_humidity_2m':60,'wind_speed_10m':8,'wind_direction_10m':90,'weather_code':2,'visibility':10000,'is_day':1,'time':'2026-11-15T12:00'},'current_units':{'temperature_2m':'°C','apparent_temperature':'°C','wind_speed_10m':'km/h'},'daily':{'temperature_2m_max':[15],'temperature_2m_min':[5]},'daily_units':{'temperature_2m_max':'°C','temperature_2m_min':'°C'},'hourly':{'time':['2026-11-15T12:00'],'precipitation_probability':[20]}}


class WeatherCache(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.home=Path(self.temp.name)
        self.cache=self.home/'.cache';self.cache.mkdir();self.api=self.cache/'open_meteo_cache.json';self.simple=self.cache/'.weather_cache'
        patch=mock.patch.multiple(w,CACHE_DIR=self.cache,API_CACHE_PATH=self.api,SIMPLE_TEXT_CACHE_PATH=self.simple,UNITS='metric',ENV_LAT=None,ENV_LON=None,ENV_PLACE=None,MANUAL_PLACE='',CACHE_TTL_SECONDS=300)
        patch.start();self.addCleanup(patch.stop)
        patch=mock.patch.object(w.SESSION,'get',side_effect=AssertionError('Unexpected real/provider HTTP call'));patch.start();self.addCleanup(patch.stop)
    def put(self,**changes):
        data={'timestamp':time.time(),'units':'metric','place':'Test Place','forecast':forecast(),'aqi':{'current':{'european_aqi':10}}};data.update(changes);self.api.write_text(json.dumps(data));return data
    def test_fresh_cache_renders_without_network_or_connectivity_probe(self):
        self.put();out=io.StringIO()
        with contextlib.redirect_stdout(out):w.main()
        value=json.loads(out.getvalue());self.assertIn('12',value['text']);self.assertTrue(self.simple.is_file())
    def test_stale_units_mismatch_is_rejected(self):
        self.put(timestamp=time.time()-1000,units='imperial');self.assertIsNone(w.try_stale_weather(45,-75))
    def test_stale_other_location_or_unknown_coordinates_is_rejected(self):
        self.put(timestamp=time.time()-1000);self.assertIsNone(w.try_stale_weather(-20,100))
        self.put(timestamp=time.time()-1000,forecast={'current':{'temperature_2m':12}});self.assertIsNone(w.try_stale_weather(45,-75))
    def test_stale_same_request_retains_details_and_is_labelled(self):
        self.put(timestamp=time.time()-1000);result=w.try_stale_weather(45,-75);self.assertIsNotNone(result);out,simple=result;self.assertIn('stale',out['class']);self.assertIn('Cached weather',out['tooltip']);self.assertIn('Test Place',simple)
    def test_geolocation_failure_never_fabricates_zero_coordinates(self):
        with mock.patch.object(w,'get_coords_from_ipwho',return_value=None),mock.patch.object(w,'get_coords_from_ipapi',return_value=None),mock.patch.object(w,'get_coords_from_ipinfo',return_value=None):self.assertIsNone(w.get_coords())
    def test_explicit_invalid_coordinates_and_failed_place_do_not_become_ip_locations(self):
        for lat,lon in [('nan','0'),('91','0'),('0','181'),('0',None)]:
            with mock.patch.object(w,'ENV_LAT',lat),mock.patch.object(w,'ENV_LON',lon):self.assertIsNone(w.get_coords())
        self.put()
        with mock.patch.object(w,'ENV_PLACE','Different Place'),mock.patch.object(w,'get_coords_from_place_name',return_value=None):self.assertIsNone(w.get_coords())
        with mock.patch.object(w,'ENV_LAT','0'),mock.patch.object(w,'ENV_LON','0'):self.assertEqual(w.get_coords(),(0.,0.))
    def test_write_cache_does_not_mutate_caller_and_replaces_complete_files(self):
        data={'forecast':forecast()};before=copy.deepcopy(data);w.write_api_cache(data);self.assertEqual(data,before);self.assertEqual(json.loads(self.api.read_text())['forecast'],before['forecast']);self.assertEqual(self.api.stat().st_mode&0o777,0o600)
        w.write_simple_text_cache('first\nsecond\n');self.assertEqual(self.simple.read_text(),'first\nsecond\n');self.assertFalse(list(self.cache.glob('.weather-*')))
    def test_replace_failure_preserves_original_and_removes_owned_temporary(self):
        self.put();before=self.api.read_bytes()
        with mock.patch.object(w.os,'replace',side_effect=PermissionError('fixture refusal')):w.write_api_cache({'forecast':forecast(temperature=99)})
        self.assertEqual(self.api.read_bytes(),before);self.assertFalse(list(self.cache.glob('.weather-*')))
    def test_linked_oversized_corrupt_future_and_nonfinite_cache_are_unavailable(self):
        target=self.home/'private';target.write_text('never overwrite');self.api.symlink_to(target);self.assertIsNone(w.read_api_cache());w.write_api_cache({'forecast':forecast()});self.assertTrue(self.api.is_symlink());self.assertEqual(target.read_text(),'never overwrite');self.api.unlink()
        for data in [b'{broken',b'x'*2097153]:self.api.write_bytes(data);self.assertIsNone(w.read_api_cache())
        self.put(timestamp=time.time()+999999);self.assertIsNone(w.read_api_cache())
        for value in [float('nan'),float('inf'),True]:self.assertIsNone(w.coerce_float(value));self.assertIsNone(w.coerce_int(value));self.assertIsNone(w.coerce_number(value))
    def test_failed_or_malformed_provider_preserves_usable_stale_cache(self):
        self.put(timestamp=time.time()-1000);before=self.api.read_bytes()
        with mock.patch.object(w,'fetch_open_meteo',return_value={'error':True}):self.assertIsNone(w.fetch_fresh_weather(45,-75))
        self.assertEqual(self.api.read_bytes(),before);self.assertIsNotNone(w.try_stale_weather(45,-75))
    def test_request_metadata_handles_forecast_grid_and_place_selection(self):
        data=self.put(forecast=forecast(46,-76),selector={'mode':'place','value':'Fixed City'},request={'latitude':45.,'longitude':-75.})
        with mock.patch.object(w,'ENV_PLACE','Fixed City'):
            self.assertEqual(w.get_coords(),(45.,-75.));self.assertIsNotNone(w.try_cached_weather(45,-75))
        with mock.patch.object(w,'ENV_PLACE','Other City'):self.assertIsNone(w.try_cached_weather(45,-75))
    def test_full_renderer_parity_against_original_source(self):
        baseline=Path(os.environ.get('WEATHER_RENDER_BASELINE','/workspace/work/weather-cache-audit-20261115/baseline-weather.py'))
        if not baseline.exists():
            import subprocess
            baseline=self.home/'baseline.py';baseline.write_bytes(subprocess.check_output(['git','-C',str(ROOT),'show','845c6d2095b64e6e4d650834a35f57e7fce351b3:config/hypr/UserScripts/Weather.py']))
        old=load(baseline,'weather_original_renderer')
        for markup in [False,True]:
            for code in [0,2,45,61,71,95,999]:
                fc=forecast();fc['current']['weather_code']=code
                with mock.patch.object(w,'TOOLTIP_MARKUP',markup),mock.patch.object(old,'TOOLTIP_MARKUP',markup),mock.patch.object(old,'UNITS','metric'):
                    self.assertEqual(w.build_output(w.Location(45,-75,'A & B'),fc,{'current':{'european_aqi':10}}),old.build_output(old.Location(45,-75,'A & B'),fc,{'current':{'european_aqi':10}}))
    def test_fixed_preference_parser_is_bounded_and_does_not_accept_links_or_controls(self):
        p=self.home/'Weather.json';self.assertIsNone(w.read_place_config(p))
        p.write_text(json.dumps({'place':'  Fixed City, Region  '}));self.assertEqual(w.read_place_config(p),'Fixed City, Region')
        for value in [False,None,'bad\nplace','x'*201]:
            p.write_text(json.dumps({'place':value}))
            with self.assertRaises(ValueError):w.read_place_config(p)
        p.unlink();p.symlink_to(self.api)
        with self.assertRaises(OSError):w.read_place_config(p)
    def test_full_place_query_uses_existing_osm_fallback_when_name_search_has_no_result(self):
        def response(data):return mock.Mock(iter_content=lambda **kw:iter([json.dumps(data).encode()]),close=lambda:None,raise_for_status=lambda:None)
        with mock.patch.object(w.SESSION,'get',side_effect=[response({'results':[]}),response([{'lat':'45','lon':'-75'}])]) as provider:
            self.assertEqual(w.get_coords_from_place_name('Fixed City, Region, Country'),(45.,-75.));self.assertEqual(provider.call_args.kwargs['params']['q'],'Fixed City, Region, Country')
    def test_provider_response_size_and_failure_close_owned_response(self):
        response=mock.Mock(iter_content=lambda **kw:iter([b'x'*2097153]),raise_for_status=lambda:None)
        with self.assertRaises(ValueError):w.response_json(response)
        response.close.assert_called_once()
        response=mock.Mock(raise_for_status=mock.Mock(side_effect=RuntimeError('provider error')))
        with self.assertRaises(RuntimeError):w.response_json(response)
        response.close.assert_called_once()
    def test_coordinate_override_cannot_be_mislabelled_as_a_different_saved_place(self):
        with mock.patch.multiple(w,ENV_LAT='45',ENV_LON='-75',ENV_PLACE='Saved Other City',ENV_PLACE_EXPLICIT=False),mock.patch.object(w,'fetch_open_meteo',return_value=forecast()),mock.patch.object(w,'fetch_aqi',return_value=None),mock.patch.object(w,'fetch_place',return_value='Coordinates City'):
            result=w.fetch_fresh_weather(45,-75);self.assertIsNotNone(result);self.assertIn('Coordinates City',result[0]['tooltip']);self.assertNotIn('Saved Other City',result[0]['tooltip'])
        with mock.patch.multiple(w,ENV_LAT='45',ENV_LON='-75',ENV_PLACE='My explicit label',ENV_PLACE_EXPLICIT=True):
            self.assertEqual(w.build_place_str(45,-75,'Coordinates City'),'My explicit label')

if __name__=='__main__':unittest.main(verbosity=2)
