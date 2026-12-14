<?php
/**
 * The connection key and the signature check.
 *
 * The app signs every request with the key and never sends the key itself. A signature covers
 * the route, the time, a one-use value and the whole body, so a captured request can be neither
 * altered nor sent again.
 *
 * @package Mr_AI_Marketer_Publisher
 */

if ( ! defined( 'ABSPATH' ) ) {
	exit;
}

class Mraim_Auth {

	/** Seconds a request's clock may differ from this server's. */
	const MAX_SKEW = 300;

	/**
	 * The stored connection, or null when no key has been created.
	 *
	 * @return array{key:string,user_id:int,created:int,last_used:int}|null
	 */
	public static function connection() {
		$stored = get_option( MRAIM_OPTION );
		return is_array( $stored ) && ! empty( $stored['key'] ) ? $stored : null;
	}

	/** Create a key for the current administrator, replacing any earlier one. */
	public static function create_key() {
		$connection = array(
			'key'       => 'mraim_' . bin2hex( random_bytes( 32 ) ),
			'user_id'   => get_current_user_id(),
			'created'   => time(),
			'last_used' => 0,
		);
		// Not autoloaded: it is needed on the app's requests, not on every page view.
		delete_option( MRAIM_OPTION );
		add_option( MRAIM_OPTION, $connection, '', 'no' );
	}

	public static function remove_key() {
		delete_option( MRAIM_OPTION );
	}

	/** Sign a value with the site's key, so the app can tell that the site holds it too. */
	public static function prove( $text ) {
		$connection = self::connection();
		return $connection ? hash_hmac( 'sha256', $text, $connection['key'] ) : '';
	}

	/**
	 * Permission check for every route. On success the request runs as the administrator who
	 * created the key.
	 *
	 * @param WP_REST_Request $request The request.
	 * @return true|WP_Error
	 */
	public static function check( $request ) {
		$connection = self::connection();
		if ( ! $connection ) {
			return self::refuse( 'mraim_not_connected', __( 'No connection key has been created on this site. Create one under Settings > Mr. AI Marketer.', 'mr-ai-marketer-publisher' ) );
		}

		$stamp     = (string) $request->get_header( 'x_mraim_timestamp' );
		$nonce     = (string) $request->get_header( 'x_mraim_nonce' );
		$signature = (string) $request->get_header( 'x_mraim_signature' );
		$body      = (string) $request->get_body();

		if ( '' === $body && (int) $request->get_header( 'content_length' ) > 0 ) {
			return new WP_Error( 'mraim_too_large', __( 'This server dropped the upload because it is larger than it accepts. Use a smaller image, or raise post_max_size.', 'mr-ai-marketer-publisher' ), array( 'status' => 413 ) );
		}
		if ( ! ctype_digit( $stamp ) || ! preg_match( '/^[a-f0-9]{32}$/', $nonce ) || '' === $signature ) {
			return self::refuse( 'mraim_unsigned', __( 'This request was not signed by Mr. AI Marketer.', 'mr-ai-marketer-publisher' ) );
		}

		$signed   = implode( "\n", array( 'POST', $request->get_route(), $stamp, $nonce, hash( 'sha256', $body ) ) );
		$expected = hash_hmac( 'sha256', $signed, $connection['key'] );
		if ( ! hash_equals( $expected, $signature ) ) {
			return self::refuse( 'mraim_bad_signature', __( 'The connection key does not match this site. Copy it again from Settings > Mr. AI Marketer.', 'mr-ai-marketer-publisher' ) );
		}
		// After the signature, so a stranger learns nothing about the clock.
		if ( abs( time() - (int) $stamp ) > self::MAX_SKEW ) {
			return self::refuse( 'mraim_clock', __( 'The clock on your computer and the clock on this server differ by more than five minutes. Correct the wrong one and try again.', 'mr-ai-marketer-publisher' ) );
		}
		$seen = 'mraim_n_' . $nonce;
		if ( get_transient( $seen ) ) {
			return self::refuse( 'mraim_replayed', __( 'This request was already used once.', 'mr-ai-marketer-publisher' ) );
		}
		set_transient( $seen, 1, 2 * self::MAX_SKEW );

		$user = get_userdata( (int) $connection['user_id'] );
		if ( ! $user || ! user_can( $user, 'publish_posts' ) || ! user_can( $user, 'upload_files' ) ) {
			return self::refuse( 'mraim_author', __( 'The person who created the connection key can no longer publish on this site. An administrator needs to create a new key.', 'mr-ai-marketer-publisher' ) );
		}
		wp_set_current_user( $user->ID );

		if ( time() - (int) $connection['last_used'] > HOUR_IN_SECONDS ) {
			$connection['last_used'] = time();
			update_option( MRAIM_OPTION, $connection, 'no' );
		}
		return true;
	}

	private static function refuse( $code, $message ) {
		return new WP_Error( $code, $message, array( 'status' => 403 ) );
	}
}
