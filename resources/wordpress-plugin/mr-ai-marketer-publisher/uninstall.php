<?php
/**
 * Deleting the plugin removes the connection key. Posts and images stay: they are the site's.
 *
 * @package Mr_AI_Marketer_Publisher
 */

if ( ! defined( 'WP_UNINSTALL_PLUGIN' ) ) {
	exit;
}

delete_option( 'mraim_connection' );
