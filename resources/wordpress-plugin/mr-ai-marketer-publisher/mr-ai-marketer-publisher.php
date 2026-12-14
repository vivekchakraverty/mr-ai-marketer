<?php
/**
 * Plugin Name:       Mr. AI Marketer Publisher
 * Plugin URI:        https://github.com/vivekchakraverty/mr-ai-marketer
 * Description:       Lets the Mr. AI Marketer desktop app publish and schedule blog posts on this site, using a connection key an administrator creates here.
 * Version:           1.0.0
 * Requires at least: 5.6
 * Requires PHP:      7.4
 * Author:            Vivek Chakraverty
 * License:           MIT
 * License URI:       https://opensource.org/licenses/MIT
 * Text Domain:       mr-ai-marketer-publisher
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

define( 'MRAIM_VERSION', '1.0.0' );
define( 'MRAIM_OPTION', 'mraim_connection' );

require_once __DIR__ . '/includes/class-mraim-auth.php';
require_once __DIR__ . '/includes/class-mraim-rest.php';
require_once __DIR__ . '/includes/class-mraim-admin.php';

add_action( 'rest_api_init', array( 'Mraim_Rest', 'register_routes' ) );

if ( is_admin() ) {
	Mraim_Admin::init();
	add_filter( 'plugin_action_links_' . plugin_basename( __FILE__ ), array( 'Mraim_Admin', 'action_links' ) );
}
